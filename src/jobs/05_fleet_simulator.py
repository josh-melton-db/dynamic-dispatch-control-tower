# Databricks notebook source
# MAGIC %md
# MAGIC # 05 — State-aware fleet simulator
# MAGIC Polls `truck_routes` from Lakebase, advances GPS, emits telemetry to bronze (ZeroBus landing zone).

# COMMAND ----------

import json
import sys
import time
from pathlib import Path

import psycopg2

_nb = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
repo_root = Path("/Workspace" + _nb).parents[2]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from src.common import config
from src.common import provision as prov
from src.common.geo import advance_along_vector, haversine_km
from src.jobs.zerobus_client import ingest_records, make_completion_event, make_gps_ping

dbutils.widgets.text("catalog", config.CATALOG)
dbutils.widgets.text("schema", config.SCHEMA)
dbutils.widgets.text("lakebase_instance", config.LAKEBASE_INSTANCE)
dbutils.widgets.text("max_ticks", "1200")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
bronze_table = f"{catalog}.{schema}.bronze_telemetry_events"
max_ticks = int(dbutils.widgets.get("max_ticks"))

state = prov.load_state()
w = prov.client()
token = prov.lakebase_token(w)

ARRIVAL_M = 10.0


def lakebase_connect():
    return psycopg2.connect(
        host=state["lakebase_dns"],
        port=5432,
        dbname=state["database"],
        user=state["admin_user"],
        password=token,
        sslmode="require",
    )


def load_fleet(cur):
    cur.execute(
        """
        SELECT l.truck_id, l.lat, l.lon, r.route_array::text
        FROM public.truck_locations l
        JOIN public.truck_routes r ON r.truck_id = l.truck_id
        JOIN public.truck_state s ON s.truck_id = l.truck_id
        WHERE s.status = 'active'
        ORDER BY l.truck_id
        """
    )
    fleet = []
    for truck_id, lat, lon, route_json in cur.fetchall():
        route = json.loads(route_json) if route_json else []
        fleet.append({"truck_id": truck_id, "lat": lat, "lon": lon, "route": route})
    return fleet


def pop_completed_stop(cur, truck_id: int, pickup_id: str | None):
    cur.execute("SELECT route_array::text FROM public.truck_routes WHERE truck_id=%s", (truck_id,))
    row = cur.fetchone()
    if not row:
        return
    route = json.loads(row[0]) if row[0] else []
    if not route:
        return
    head = route[0]
    if pickup_id and head.get("stop_id") != pickup_id and head.get("pickup_id") != pickup_id:
        return
    new_route = route[1:]
    stop_id = str(head.get("stop_id") or head.get("pickup_id"))
    stop_type = head.get("stop_type", "pickup" if stop_id.startswith("PKG-") else "delivery")
    size_units = int(head.get("size_units", 0))
    cur.execute(
        "UPDATE public.truck_routes SET route_array=%s::jsonb, version=version+1, updated_at=now() WHERE truck_id=%s",
        (json.dumps(new_route), truck_id),
    )
    if stop_type == "delivery":
        cur.execute(
            """
            UPDATE public.truck_state
            SET remaining_capacity = LEAST(total_capacity, remaining_capacity + %s)
            WHERE truck_id = %s
            """,
            (size_units, truck_id),
        )
        cur.execute(
            "UPDATE public.delivery_requests SET status='completed', completed_at=now() WHERE delivery_id=%s",
            (stop_id,),
        )
    else:
        cur.execute(
            """
            UPDATE public.truck_state
            SET remaining_capacity = GREATEST(0, remaining_capacity - %s)
            WHERE truck_id = %s
            """,
            (size_units, truck_id),
        )
        cur.execute(
            "UPDATE public.pickup_requests SET status='completed' WHERE pickup_id=%s",
            (stop_id,),
        )


print(f"Starting simulator for up to {max_ticks} ticks -> {bronze_table}")

for tick in range(max_ticks):
    conn = lakebase_connect()
    cur = conn.cursor()
    fleet = load_fleet(cur)
    batch = []

    for truck in fleet:
        truck_id = truck["truck_id"]
        lat, lon = truck["lat"], truck["lon"]
        route = truck["route"]
        if not route:
            batch.append(make_gps_ping(truck_id, lat, lon, 0.0, 0.0))
            continue

        target = route[0]
        tlat, tlon = float(target["lat"]), float(target["lon"])
        dist_m = haversine_km(lat, lon, tlat, tlon) * 1000

        if dist_m <= ARRIVAL_M:
            pickup_id = target.get("pickup_id") or target.get("stop_id")
            batch.append(make_completion_event(truck_id, str(pickup_id)))
            pop_completed_stop(cur, truck_id, str(pickup_id) if pickup_id else None)
            conn.commit()
            lat, lon, heading = tlat, tlon, 0.0
        else:
            new_lat, new_lon, heading = advance_along_vector(
                lat, lon, tlat, tlon, config.SIM_SPEED_MPS * config.SIM_TICK_SECONDS
            )
            lat, lon = new_lat, new_lon

        cur.execute(
            "UPDATE public.truck_locations SET lat=%s, lon=%s, heading=%s, speed_mph=%s, updated_at=now() WHERE truck_id=%s",
            (lat, lon, heading, config.SIM_SPEED_MPS * 2.237, truck_id),
        )
        batch.append(make_gps_ping(truck_id, lat, lon, heading, config.SIM_SPEED_MPS * 2.237))

    conn.commit()
    cur.close()
    conn.close()

    n = ingest_records(spark, bronze_table, batch)
    if tick % 10 == 0:
        print(f"tick={tick} trucks={len(fleet)} events={n}")
    time.sleep(config.SIM_TICK_SECONDS)

print("Simulator finished")
