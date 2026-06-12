"""Lakebase access for the Databricks App backend."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Any, Generator

import psycopg2
from databricks.sdk import WorkspaceClient

from src.app.backend import config


def _workspace() -> WorkspaceClient:
    return WorkspaceClient()


def _connect():
    w = _workspace()
    inst = config.LAKEBASE_INSTANCE
    cred = w.database.generate_database_credential(instance_names=[inst])
    host = os.environ.get("LAKEBASE_HOST")
    if not host:
        inst_obj = w.database.get_database_instance(name=inst)
        host = inst_obj.read_write_dns
    user = w.current_user.me().user_name
    if os.environ.get("DATABRICKS_APP_PORT"):
        # App service principal path when deployed
        app_sp = os.environ.get("DATABRICKS_CLIENT_ID")
        if app_sp:
            user = app_sp
    return psycopg2.connect(
        host=host,
        port=5432,
        dbname=config.LAKEBASE_DB,
        user=user,
        password=cred.token,
        sslmode="require",
    )


@contextmanager
def get_conn() -> Generator[Any, None, None]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_state() -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT l.truck_id, l.lat, l.lon, l.heading, l.speed_mph,
                   s.current_hex, s.remaining_capacity, r.route_array::text, r.version
            FROM public.truck_locations l
            JOIN public.truck_state s ON s.truck_id = l.truck_id
            JOIN public.truck_routes r ON r.truck_id = l.truck_id
            ORDER BY l.truck_id
            """
        )
        trucks = []
        for row in cur.fetchall():
            trucks.append({
                "truck_id": row[0],
                "lat": row[1],
                "lon": row[2],
                "heading": row[3],
                "speed_mph": row[4],
                "current_hex": row[5],
                "remaining_capacity": row[6],
                "route_array": json.loads(row[7]) if row[7] else [],
                "version": row[8],
            })
        cur.execute(
            "SELECT pickup_id, lat, lon, size_units, status, assigned_truck_id FROM public.pickup_requests ORDER BY created_at DESC LIMIT 100"
        )
        pickups = [
            {
                "pickup_id": r[0],
                "lat": r[1],
                "lon": r[2],
                "size_units": r[3],
                "status": r[4],
                "assigned_truck_id": r[5],
            }
            for r in cur.fetchall()
        ]
        cur.close()
    return {"trucks": trucks, "pickups": pickups}


def commit_pickup_assignment(
    pickup_id: str,
    lat: float,
    lon: float,
    size_units: int,
    assignment: dict[str, Any],
) -> dict[str, Any]:
    truck_id = assignment["assigned_truck_id"]
    version = assignment["expected_route_version"]
    new_route = json.dumps(assignment["new_route_array"])

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO public.pickup_requests (pickup_id, lat, lon, size_units, status)
            VALUES (%s,%s,%s,%s,'pending')
            ON CONFLICT (pickup_id) DO NOTHING
            """,
            (pickup_id, lat, lon, size_units),
        )
        cur.execute(
            """
            UPDATE public.truck_routes
            SET route_array = %s::jsonb, version = version + 1, updated_at = now()
            WHERE truck_id = %s AND version = %s
            """,
            (new_route, truck_id, version),
        )
        if cur.rowcount == 0:
            raise ValueError("version_conflict")

        cur.execute(
            """
            UPDATE public.truck_state
            SET remaining_capacity = remaining_capacity - %s
            WHERE truck_id = %s AND remaining_capacity >= %s
            """,
            (size_units, truck_id, size_units),
        )
        if cur.rowcount == 0:
            raise ValueError("capacity_conflict")

        cur.execute(
            """
            UPDATE public.pickup_requests
            SET status='assigned', assigned_truck_id=%s, assigned_at=now()
            WHERE pickup_id=%s
            """,
            (truck_id, pickup_id),
        )
        cur.execute(
            """
            INSERT INTO public.routing_decisions
              (pickup_id, assigned_truck_id, insertion_index, route_array, marginal_km, committed)
            VALUES (%s,%s,%s,%s::jsonb,%s,true)
            """,
            (
                pickup_id,
                truck_id,
                assignment.get("insertion_index"),
                new_route,
                assignment.get("marginal_km"),
            ),
        )
        cur.close()
    return {"status": "committed", "pickup_id": pickup_id, "truck_id": truck_id}
