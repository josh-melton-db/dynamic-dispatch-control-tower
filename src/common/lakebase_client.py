"""Lakebase connection helpers — extracted from lakebase_serving_poc/model.py."""
from __future__ import annotations

import os
from typing import Any

import psycopg2
from databricks.sdk import WorkspaceClient


class LakebaseConnection:
    """Pooled Lakebase Postgres connection with OAuth token refresh on reconnect."""

    def __init__(
        self,
        *,
        host: str,
        database: str,
        instance: str,
        user: str,
        workspace_client: WorkspaceClient | None = None,
        host_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
    ):
        self._host = host
        self._database = database
        self._instance = instance
        self._user = user
        self._conn: Any = None

        if workspace_client is not None:
            self._w = workspace_client
        else:
            self._w = WorkspaceClient(
                host=host_url or os.environ["DATABRICKS_HOST_URL"],
                client_id=client_id or os.environ["SP_CLIENT_ID"],
                client_secret=client_secret or os.environ["SP_CLIENT_SECRET"],
            )

    def _connect(self):
        token = self._w.database.generate_database_credential(
            instance_names=[self._instance]
        ).token
        return psycopg2.connect(
            host=self._host,
            port=5432,
            dbname=self._database,
            user=self._user,
            password=token,
            sslmode="require",
            connect_timeout=15,
        )

    def cursor(self):
        if self._conn is None or self._conn.closed:
            self._conn = self._connect()
        try:
            cur = self._conn.cursor()
            cur.execute("SELECT 1;")
            cur.fetchone()
            return cur
        except psycopg2.Error:
            self._conn = self._connect()
            return self._conn.cursor()

    def commit(self):
        if self._conn and not self._conn.closed:
            self._conn.commit()

    def rollback(self):
        if self._conn and not self._conn.closed:
            self._conn.rollback()

    def close(self):
        if self._conn and not self._conn.closed:
            self._conn.close()
            self._conn = None

    @classmethod
    def from_env(cls, user_env: str = "SP_CLIENT_ID") -> "LakebaseConnection":
        return cls(
            host=os.environ["LAKEBASE_HOST"],
            database=os.environ.get("LAKEBASE_DB", "databricks_postgres"),
            instance=os.environ["LAKEBASE_INSTANCE"],
            user=os.environ[user_env],
        )
