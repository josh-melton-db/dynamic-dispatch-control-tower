"""Pre-flight — reproduce the endpoint's auth path using ONLY the SP creds.

No user credentials involved. This is exactly what predict() will do:
  M2M OAuth (client_id/secret) -> generate_database_credential -> psycopg2.
"""
import psycopg2
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import database as db

import config
import lib

state = lib.load_state()

# Build a WorkspaceClient authenticated AS THE SERVICE PRINCIPAL (M2M OAuth).
sp_w = WorkspaceClient(
    host=state["workspace_host"],
    client_id=state["sp_application_id"],
    client_secret=state["sp_client_secret"],
)
cred = sp_w.database.generate_database_credential(instance_names=[config.LAKEBASE_INSTANCE])
print("SP minted a Lakebase credential OK")

conn = psycopg2.connect(
    host=state["lakebase_dns"], port=5432, dbname=state["database"],
    user=state["sp_application_id"], password=cred.token,
    sslmode="require", connect_timeout=15,
)
cur = conn.cursor()
cur.execute("SELECT current_user, count(*) FROM public.truck_state;")
row = cur.fetchone()
print(f"connected as pg role '{row[0]}', truck_state rows = {row[1]}")
cur.execute("SELECT truck_id, current_hex, remaining_capacity FROM public.truck_state ORDER BY truck_id;")
for r in cur.fetchall():
    print("  ", r)
cur.close(); conn.close()
print("SP PATH OK")
