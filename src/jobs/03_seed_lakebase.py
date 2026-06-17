# Databricks notebook source
# MAGIC %md
# MAGIC # 03 — Seed Lakebase operational tables and grant solver SP

# COMMAND ----------

import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2

_nb = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
repo_root = Path("/Workspace" + _nb).parents[2]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from src.common import config
from src.common import provision as prov
from src.common.geo import lat_lon_to_hex
from src.common.schema_sql import LAKEBASE_DDL

dbutils.widgets.text("catalog", config.CATALOG)
dbutils.widgets.text("schema", config.SCHEMA)
dbutils.widgets.text("lakebase_instance", config.LAKEBASE_INSTANCE)
dbutils.widgets.text("truck_count", str(config.DEMO_TRUCK_COUNT))
dbutils.widgets.text("delivery_count", "220")

truck_count = int(dbutils.widgets.get("truck_count"))
delivery_count = int(dbutils.widgets.get("delivery_count"))
state = prov.load_state()
w = prov.client()
token = prov.lakebase_token(w)

conn = psycopg2.connect(
    host=state["lakebase_dns"],
    port=5432,
    dbname=state["database"],
    user=state["admin_user"],
    password=token,
    sslmode="require",
)
conn.autocommit = True
cur = conn.cursor()

for stmt in LAKEBASE_DDL.strip().split(";\n\n"):
    if stmt.strip():
        cur.execute(stmt + ";")

solver_role = state["solver_sp_application_id"]
cur.execute(f'GRANT CONNECT ON DATABASE {config.LAKEBASE_DATABASE} TO "{solver_role}";')
cur.execute(f'GRANT USAGE ON SCHEMA public TO "{solver_role}";')
cur.execute(
    f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{solver_role}";'
)

# Clear and reseed
cur.execute("TRUNCATE public.routing_decisions RESTART IDENTITY CASCADE;")
cur.execute(
    "TRUNCATE public.pickup_requests, public.delivery_requests, public.truck_routes, public.truck_locations, public.truck_state RESTART IDENTITY CASCADE;"
)

random.seed(42)
shift_end = datetime.now(timezone.utc) + timedelta(hours=6)

for truck_id in range(1, truck_count + 1):
    lat = config.DEMO_CENTER_LAT + random.uniform(-0.06, 0.06)
    lon = config.DEMO_CENTER_LON + random.uniform(-0.08, 0.08)
    hex_id = lat_lon_to_hex(lat, lon)
    capacity = random.choice([10, 12, 15, 18])

    cur.execute(
        "INSERT INTO public.truck_locations (truck_id, lat, lon, heading, speed_mph, updated_at) VALUES (%s,%s,%s,%s,%s,now())",
        (truck_id, lat, lon, random.uniform(0, 360), 28.0),
    )
    cur.execute(
        "INSERT INTO public.truck_state (truck_id, current_hex, total_capacity, remaining_capacity, shift_ends_at, status) VALUES (%s,%s,%s,%s,%s,'active')",
        (truck_id, hex_id, capacity, capacity, shift_end),
    )
    cur.execute(
        "INSERT INTO public.truck_routes (truck_id, route_array, version, updated_at) VALUES (%s,%s::jsonb,1,now())",
        (truck_id, json.dumps([])),
    )

for delivery_idx in range(1, delivery_count + 1):
    lat = config.DEMO_CENTER_LAT + random.uniform(-0.075, 0.075)
    lon = config.DEMO_CENTER_LON + random.uniform(-0.105, 0.105)
    size_units = random.choice([1, 1, 1, 2, 2, 3])
    cur.execute(
        """
        INSERT INTO public.delivery_requests (delivery_id, lat, lon, size_units, status)
        VALUES (%s,%s,%s,%s,'pending')
        """,
        (f"D-{delivery_idx:04d}", lat, lon, size_units),
    )

cur.close()
conn.close()
print(json.dumps({"seeded_trucks": truck_count, "seeded_deliveries": delivery_count, "solver_role": solver_role}, indent=2))
