# Databricks notebook source
# MAGIC %md
# MAGIC # 06 — Initialize optimized delivery routes

# COMMAND ----------

import json
import sys
from pathlib import Path

import psycopg2

_nb = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
repo_root = Path("/Workspace" + _nb).parents[2]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from src.common import config
from src.common import provision as prov
from src.solver.batch_vrp import BatchDelivery, BatchTruck, solve_batch_routes

dbutils.widgets.text("catalog", config.CATALOG)
dbutils.widgets.text("schema", config.SCHEMA)
dbutils.widgets.text("lakebase_instance", config.LAKEBASE_INSTANCE)
dbutils.widgets.text("solver_time_s", "20")

state = prov.load_state()
w = prov.client()
token = prov.lakebase_token(w)
solver_time_s = int(dbutils.widgets.get("solver_time_s"))

conn = psycopg2.connect(
    host=state["lakebase_dns"],
    port=5432,
    dbname=state["database"],
    user=state["admin_user"],
    password=token,
    sslmode="require",
)
conn.autocommit = False
cur = conn.cursor()

cur.execute(
    """
    SELECT s.truck_id, l.lat, l.lon, s.total_capacity
    FROM public.truck_state s
    JOIN public.truck_locations l ON l.truck_id = s.truck_id
    WHERE s.status = 'active'
    ORDER BY s.truck_id
    """
)
trucks = [BatchTruck(truck_id=r[0], lat=float(r[1]), lon=float(r[2]), total_capacity=int(r[3])) for r in cur.fetchall()]

cur.execute(
    """
    SELECT delivery_id, lat, lon, size_units
    FROM public.delivery_requests
    WHERE status = 'pending'
    ORDER BY delivery_id
    """
)
deliveries = [
    BatchDelivery(delivery_id=r[0], lat=float(r[1]), lon=float(r[2]), size_units=int(r[3]))
    for r in cur.fetchall()
]

plan = solve_batch_routes(trucks, deliveries, time_limit_s=solver_time_s)

for truck in trucks:
    route = plan.routes.get(truck.truck_id, [])
    planned_load = plan.planned_load_by_truck.get(truck.truck_id, 0)
    cur.execute(
        """
        UPDATE public.truck_routes
        SET route_array = %s::jsonb, version = version + 1, updated_at = now()
        WHERE truck_id = %s
        """,
        (json.dumps(route), truck.truck_id),
    )
    cur.execute(
        """
        UPDATE public.truck_state
        SET remaining_capacity = GREATEST(total_capacity - %s, 0)
        WHERE truck_id = %s
        """,
        (planned_load, truck.truck_id),
    )

assigned_ids = [stop["stop_id"] for route in plan.routes.values() for stop in route]
if assigned_ids:
    cur.execute(
        """
        UPDATE public.delivery_requests
        SET status = 'assigned', assigned_truck_id = assigned.truck_id, assigned_at = now()
        FROM (
          SELECT truck_id, jsonb_array_elements(route_array)->>'stop_id' AS delivery_id
          FROM public.truck_routes
        ) assigned
        WHERE public.delivery_requests.delivery_id = assigned.delivery_id
        """,
    )

if plan.dropped_delivery_ids:
    cur.execute(
        "UPDATE public.delivery_requests SET status = 'dropped' WHERE delivery_id = ANY(%s)",
        (plan.dropped_delivery_ids,),
    )

conn.commit()
cur.close()
conn.close()

print(
    json.dumps(
        {
            "trucks": len(trucks),
            "deliveries": len(deliveries),
            "assigned": len(assigned_ids),
            "dropped": len(plan.dropped_delivery_ids),
        },
        indent=2,
    )
)
