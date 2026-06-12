"""The served model (logged via MLflow 'models from code').

This is the heart of the proof: inside a Model Serving endpoint, predict()
authenticates AS THE SERVICE PRINCIPAL using injected env vars, mints a
short-lived Lakebase credential, and queries Postgres directly. No user
identity and no Feature Store are involved.

Connection handling mirrors the production pattern: a single connection is
held per replica and lazily (re)opened with a freshly minted token whenever it
is missing or has dropped. The OAuth token only matters at connect time, so a
live session survives token expiry; a dropped session reconnects with a new
token.
"""
import json
import os

import mlflow
import pandas as pd
import psycopg2
from databricks.sdk import WorkspaceClient


class LakebaseSolverProbe(mlflow.pyfunc.PythonModel):
    def load_context(self, context):
        self._conn = None
        self._host = os.environ["LAKEBASE_HOST"]
        self._db = os.environ.get("LAKEBASE_DB", "databricks_postgres")
        self._instance = os.environ["LAKEBASE_INSTANCE"]
        self._sp_id = os.environ["SP_CLIENT_ID"]
        # WorkspaceClient authenticates as the SP via M2M OAuth.
        self._w = WorkspaceClient(
            host=os.environ["DATABRICKS_HOST_URL"],
            client_id=os.environ["SP_CLIENT_ID"],
            client_secret=os.environ["SP_CLIENT_SECRET"],
        )

    def _connect(self):
        token = self._w.database.generate_database_credential(
            instance_names=[self._instance]
        ).token
        return psycopg2.connect(
            host=self._host, port=5432, dbname=self._db,
            user=self._sp_id, password=token,
            sslmode="require", connect_timeout=15,
        )

    def _cursor(self):
        if self._conn is None or self._conn.closed:
            self._conn = self._connect()
        try:
            cur = self._conn.cursor()
            cur.execute("SELECT 1;")
            cur.fetchone()
            return cur
        except psycopg2.Error:
            # stale/dropped session — reconnect with a fresh token
            self._conn = self._connect()
            return self._conn.cursor()

    def predict(self, context, model_input, params=None):
        # Accept a candidate-lookup style request: list of current_hex values,
        # or empty -> return all trucks. Mirrors the solver's candidate query.
        if hasattr(model_input, "to_dict"):
            records = model_input.to_dict(orient="records")
        elif isinstance(model_input, dict):
            records = model_input.get("dataframe_records") or [model_input]
        else:
            records = list(model_input)

        cur = self._cursor()
        out = []
        for rec in (records or [{}]):
            hexes = rec.get("current_hex") if isinstance(rec, dict) else None
            if hexes:
                if isinstance(hexes, str):
                    hexes = [hexes]
                cur.execute(
                    "SELECT truck_id, current_hex, remaining_capacity "
                    "FROM public.truck_state WHERE current_hex = ANY(%s) "
                    "ORDER BY truck_id;",
                    (list(hexes),),
                )
            else:
                cur.execute(
                    "SELECT truck_id, current_hex, remaining_capacity "
                    "FROM public.truck_state ORDER BY truck_id;"
                )
            rows = cur.fetchall()
            out.append({
                "connected_as": _whoami(cur),
                "candidates": [
                    {"truck_id": r[0], "current_hex": r[1], "remaining_capacity": r[2]}
                    for r in rows
                ],
            })
        cur.close()
        return pd.DataFrame({"result": [json.dumps(x) for x in out]})


def _whoami(cur):
    cur.execute("SELECT current_user;")
    return cur.fetchone()[0]


mlflow.models.set_model(LakebaseSolverProbe())
