"""ZeroBus / telemetry ingest helpers.

Prefers ZeroBus REST when credentials are configured; otherwise appends
directly to the UC bronze Delta table (same contract the Lakeflow pipeline reads).
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any


def _now_ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_gps_ping(
    truck_id: int,
    lat: float,
    lon: float,
    heading: float,
    speed_mph: float,
) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": "gps_ping",
        "truck_id": truck_id,
        "latitude": lat,
        "longitude": lon,
        "heading": heading,
        "speed_mph": speed_mph,
        "pickup_id": None,
        "event_ts": _now_ts(),
    }


def make_completion_event(truck_id: int, pickup_id: str) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": "completion_event",
        "truck_id": truck_id,
        "latitude": None,
        "longitude": None,
        "heading": None,
        "speed_mph": None,
        "pickup_id": pickup_id,
        "event_ts": _now_ts(),
    }


def _telemetry_schema():
    from pyspark.sql.types import (
        DoubleType,
        IntegerType,
        StringType,
        StructField,
        StructType,
    )

    return StructType(
        [
            StructField("event_id", StringType(), False),
            StructField("event_type", StringType(), False),
            StructField("truck_id", IntegerType(), False),
            StructField("latitude", DoubleType(), True),
            StructField("longitude", DoubleType(), True),
            StructField("heading", DoubleType(), True),
            StructField("speed_mph", DoubleType(), True),
            StructField("pickup_id", StringType(), True),
            StructField("event_ts", StringType(), False),
            StructField("ingested_at", StringType(), False),
        ]
    )


def ingest_records_spark(spark, table_fqn: str, records: list[dict[str, Any]]) -> int:
    """Append telemetry rows to bronze Delta (ZeroBus-compatible landing zone)."""
    if not records:
        return 0
    from pyspark.sql import functions as F

    normalized = []
    for rec in records:
        row = dict(rec)
        row.setdefault("ingested_at", _now_ts())
        normalized.append(row)
    df = spark.createDataFrame(normalized, schema=_telemetry_schema())
    df = df.withColumn("event_ts", F.to_timestamp("event_ts")).withColumn(
        "ingested_at", F.to_timestamp("ingested_at")
    )
    df.write.format("delta").mode("append").saveAsTable(table_fqn)
    return len(records)


def ingest_records_zerobus_rest(records: list[dict[str, Any]]) -> int:
    """Optional ZeroBus REST path when workspace credentials are present."""
    endpoint = os.environ.get("ZEROBUS_REST_ENDPOINT")
    table_name = os.environ.get("ZEROBUS_TARGET_TABLE")
    if not endpoint or not table_name:
        return 0
    try:
        import httpx
        from databricks.sdk import WorkspaceClient

        w = WorkspaceClient()
        token = w.config.token
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        count = 0
        with httpx.Client(timeout=30.0) as client:
            for rec in records:
                resp = client.post(
                    f"{endpoint}/ingest",
                    headers=headers,
                    json={"table_name": table_name, "record": rec},
                )
                resp.raise_for_status()
                count += 1
        return count
    except Exception:
        return 0


def ingest_records(spark, table_fqn: str, records: list[dict[str, Any]]) -> int:
    via_rest = ingest_records_zerobus_rest(records)
    if via_rest:
        return via_rest
    return ingest_records_spark(spark, table_fqn, records)
