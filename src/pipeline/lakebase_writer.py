"""Lakebase upsert writer for Lakeflow foreach_batch_sink."""
from __future__ import annotations

import json
import os
import urllib.request

import psycopg2
from pyspark.dbutils import DBUtils
from pyspark.sql import DataFrame


def _conf_get(spark_session, key: str) -> str | None:
    try:
        return spark_session.conf.get(key)
    except Exception:
        return None


def _workspace_auth(spark_session) -> tuple[str, str, str]:
    """Resolve workspace URL, API token, and user for Lakebase credential minting."""
    workspace_url = _conf_get(spark_session, "dispatch.workspace_host") or _conf_get(
        spark_session, "spark.databricks.workspaceUrl"
    ) or (
        _conf_get(spark_session, "spark.databricks.api.url") or ""
    ).removesuffix("/api/2.0")

    api_token = os.environ.get("DATABRICKS_TOKEN") or os.environ.get("DB_TOKEN")
    api_token = api_token or _conf_get(spark_session, "spark.databricks.token") or _conf_get(
        spark_session, "spark.databricks.pat"
    )

    user = (
        _conf_get(spark_session, "spark.databricks.clusterUsageTags.clusterOwnerUserName")
        or _conf_get(spark_session, "spark.databricks.user")
    )

    if api_token and workspace_url and user:
        return workspace_url.rstrip("/"), api_token, user

    try:
        from databricks.sdk import WorkspaceClient

        w = WorkspaceClient()
        host = w.config.host
        token = w.config.token
        if host and not token:
            # Serverless/native auth: token not on config, extract from auth headers
            try:
                header_factory = w.config.authenticate()
                if callable(header_factory):
                    auth_headers = header_factory()
                elif isinstance(header_factory, dict):
                    auth_headers = header_factory
                else:
                    auth_headers = {}
                auth_val = auth_headers.get("Authorization", "")
                if auth_val.startswith("Bearer "):
                    token = auth_val[7:]
            except Exception:
                pass
        if host and token:
            user = user or w.current_user.me().user_name
            return host.rstrip("/"), token, user
    except Exception:
        pass

    try:
        dbutils = DBUtils(spark_session)
        ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()
        return (
            workspace_url.rstrip("/") if workspace_url else ctx.apiUrl().get().removesuffix("/api/2.0"),
            api_token or ctx.apiToken().get(),
            user or ctx.userName().get(),
        )
    except Exception:
        pass

    raise RuntimeError(
        "Unable to resolve workspace credentials for Lakebase token minting. "
        "Ensure 'databricks-sdk' is installed or set DATABRICKS_TOKEN in the environment."
    )


def _lakebase_token(spark_session, instance: str) -> tuple[str, str]:
    """Mint a Lakebase credential using the pipeline user's workspace token."""
    workspace_url, api_token, user = _workspace_auth(spark_session)
    req = urllib.request.Request(
        f"{workspace_url}/api/2.0/database/credentials",
        data=json.dumps({"instance_names": [instance]}).encode(),
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode())
    return user, payload["token"]


class LakebaseTelemetryWriter:
    """Upserts silver telemetry micro-batches into Lakebase operational tables."""

    def __init__(self):
        self._conn = None

    def _connect(self, spark_session):
        host = spark_session.conf.get("dispatch.lakebase_host")
        if not host:
            raise RuntimeError("Set pipeline configuration dispatch.lakebase_host to the Lakebase DNS hostname")
        instance = spark_session.conf.get("dispatch.lakebase_instance")
        database = spark_session.conf.get("dispatch.lakebase_db", "databricks_postgres")
        user, token = _lakebase_token(spark_session, instance)
        return psycopg2.connect(
            host=host, port=5432, dbname=database, user=user, password=token, sslmode="require"
        )

    def write_batch(self, df: DataFrame, batch_id: int) -> None:
        rows = df.collect()
        if not rows:
            return
        if self._conn is None or self._conn.closed:
            self._conn = self._connect(df.sparkSession)
        cur = self._conn.cursor()
        for row in rows:
            event_type = row["event_type"]
            if event_type == "gps_ping":
                cur.execute(
                    """
                    INSERT INTO public.truck_locations (truck_id, lat, lon, heading, speed_mph, updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (truck_id) DO UPDATE SET
                      lat = EXCLUDED.lat,
                      lon = EXCLUDED.lon,
                      heading = EXCLUDED.heading,
                      speed_mph = EXCLUDED.speed_mph,
                      updated_at = EXCLUDED.updated_at
                    WHERE public.truck_locations.updated_at IS NULL
                       OR EXCLUDED.updated_at >= public.truck_locations.updated_at
                    """,
                    (
                        row["truck_id"],
                        row["latitude"],
                        row["longitude"],
                        row["heading"],
                        row["speed_mph"],
                        row["event_ts"],
                    ),
                )
                cur.execute(
                    """
                    UPDATE public.truck_state
                    SET current_hex = %s
                    WHERE truck_id = %s
                    """,
                    (row["current_hex"], row["truck_id"]),
                )
            elif event_type == "completion_event":
                pickup_id = row.get("pickup_id")
                if pickup_id:
                    cur.execute(
                        "UPDATE public.pickup_requests SET status='completed' WHERE pickup_id=%s",
                        (pickup_id,),
                    )
                    cur.execute(
                        "UPDATE public.delivery_requests SET status='completed', completed_at=COALESCE(completed_at, now()) WHERE delivery_id=%s",
                        (pickup_id,),
                    )
        self._conn.commit()
        cur.close()
