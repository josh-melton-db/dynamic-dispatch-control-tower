#!/usr/bin/env python3
"""Post-deploy workspace smoke tests (DEFAULT profile)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import psycopg2
from databricks.sdk import WorkspaceClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.common import config

LAKEBASE_HOST = "ep-morning-tree-d8xklub4.database.us-east-2.cloud.databricks.com"
ENDPOINT = config.ENDPOINT_NAME


def lakebase_conn(w: WorkspaceClient):
    token = w.database.generate_database_credential(
        instance_names=[config.LAKEBASE_INSTANCE]
    ).token
    user = w.current_user.me().user_name
    return psycopg2.connect(
        host=LAKEBASE_HOST,
        port=5432,
        dbname=config.LAKEBASE_DATABASE,
        user=user,
        password=token,
        sslmode="require",
    )


def test_lakebase_seed(w: WorkspaceClient) -> None:
    conn = lakebase_conn(w)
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


def _sample_truck_lat_lon(w: WorkspaceClient) -> tuple[float, float]:
    conn = lakebase_conn(w)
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


def test_solver_endpoint(w: WorkspaceClient) -> dict:
    lat, lon = _sample_truck_lat_lon(w)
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
    w = WorkspaceClient(profile="DEFAULT")
    test_lakebase_seed(w)
    assignment = test_solver_endpoint(w)
    test_bronze_table(w)
    print(json.dumps({"e2e": "passed", "assignment": assignment}, indent=2))


if __name__ == "__main__":
    main()
