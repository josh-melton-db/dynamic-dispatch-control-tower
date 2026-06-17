#!/usr/bin/env python3
"""Post-deploy workspace smoke tests.

Uses your Databricks CLI profile and Lakebase instance from config/env.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import psycopg2
from databricks.sdk import WorkspaceClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.common import config

ENDPOINT = config.ENDPOINT_NAME


def _resolve_lakebase_host(w: WorkspaceClient, explicit: str | None) -> str:
    if explicit:
        return explicit
    env_host = os.environ.get("DISPATCH_LAKEBASE_HOST") or os.environ.get("LAKEBASE_HOST")
    if env_host:
        return env_host
    inst = w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)
    host = inst.read_write_dns
    if not host:
        raise SystemExit(
            "Lakebase host not set. Pass --lakebase-host or set DISPATCH_LAKEBASE_HOST / LAKEBASE_HOST."
        )
    return host


def lakebase_conn(w: WorkspaceClient, host: str):
    token = w.database.generate_database_credential(
        instance_names=[config.LAKEBASE_INSTANCE]
    ).token
    user = w.current_user.me().user_name
    return psycopg2.connect(
        host=host,
        port=5432,
        dbname=config.LAKEBASE_DATABASE,
        user=user,
        password=token,
        sslmode="require",
    )


def test_lakebase_seed(w: WorkspaceClient, host: str) -> None:
    conn = lakebase_conn(w, host)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM public.truck_state WHERE status='active'")
    trucks = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM public.truck_routes")
    routes = cur.fetchone()[0]
    cur.close()
    conn.close()
    assert trucks >= 50, f"expected >=50 trucks, got {trucks}"
    assert routes >= 50, f"expected >=50 routes, got {routes}"
    print(f"lakebase_seed: ok ({trucks} trucks, {routes} routes)")


def _sample_truck_lat_lon(w: WorkspaceClient, host: str) -> tuple[float, float]:
    conn = lakebase_conn(w, host)
    cur = conn.cursor()
    cur.execute(
        "SELECT l.lat, l.lon FROM public.truck_locations l "
        "JOIN public.truck_state s ON s.truck_id = l.truck_id "
        "WHERE s.status = 'active' LIMIT 1"
    )
    lat, lon = cur.fetchone()
    cur.close()
    conn.close()
    return float(lat), float(lon)


def test_solver_endpoint(w: WorkspaceClient, host: str) -> dict:
    lat, lon = _sample_truck_lat_lon(w, host)
    resp = w.serving_endpoints.query(
        name=ENDPOINT,
        dataframe_records=[
            {"pickup_id": "PKG-E2E-1", "lat": lat, "lon": lon, "size_units": 1}
        ],
    )
    preds = resp.predictions
    assert preds, resp
    row = preds[0]
    raw = row.get("result") if isinstance(row, dict) else getattr(row, "result", None)
    result = json.loads(raw)
    print("solver_invocation:", json.dumps(result, indent=2))
    if "error" in result:
        raise AssertionError(f"solver returned error: {result}")
    assert "assigned_truck_id" in result
    return result


def test_bronze_table(w: WorkspaceClient) -> None:
    from databricks.sdk.service.sql import StatementState

    wh = next(w.warehouses.list())
    stmt = w.statement_execution.execute_statement(
        warehouse_id=wh.id,
        statement=f"SELECT COUNT(*) AS n FROM {config.BRONZE_TELEMETRY_TABLE}",
        wait_timeout="50s",
    )
    while stmt.status.state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(2)
        stmt = w.statement_execution.get_statement(statement_id=stmt.statement_id)
    if stmt.status.state != StatementState.SUCCEEDED:
        raise RuntimeError(f"SQL failed: {stmt.status}")
    n = int(stmt.result.data_array[0][0])
    print(f"bronze_telemetry_rows: {n}")


def main():
    parser = argparse.ArgumentParser(description="Post-deploy smoke tests for dispatch accelerator")
    parser.add_argument(
        "--profile",
        default=os.environ.get("DATABRICKS_CONFIG_PROFILE")
        or os.environ.get("DATABRICKS_PROFILE"),
        help="Databricks CLI profile (default: active CLI profile)",
    )
    parser.add_argument(
        "--lakebase-host",
        default=None,
        help="Lakebase read-write DNS (default: DISPATCH_LAKEBASE_HOST / LAKEBASE_HOST / instance API)",
    )
    args = parser.parse_args()

    w = WorkspaceClient(profile=args.profile) if args.profile else WorkspaceClient()
    host = _resolve_lakebase_host(w, args.lakebase_host)
    print(f"profile: {args.profile or '(default)'}")
    print(f"lakebase_host: {host}")

    test_lakebase_seed(w, host)
    assignment = test_solver_endpoint(w, host)
    test_bronze_table(w)
    print(json.dumps({"e2e": "passed", "assignment": assignment}, indent=2))


if __name__ == "__main__":
    main()
