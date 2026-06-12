#!/usr/bin/env python3
"""Grant the Databricks App service principal read/write on Lakebase tables."""
from __future__ import annotations

import argparse
import subprocess
import json

import psycopg2
from databricks.sdk import WorkspaceClient

from src.common import config
from src.common import provision as prov


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="DEFAULT")
    parser.add_argument("--app-name", default=config.APP_NAME)
    args = parser.parse_args()

    w = WorkspaceClient(profile=args.profile)
    app = w.apps.get(name=args.app_name)
    app_sp = app.service_principal_client_id
    if not app_sp:
        raise SystemExit("App service principal not found — deploy the app first")

    state = prov.load_state()
    prov.ensure_pg_role_for_sp(w, app_sp)
    token = prov.lakebase_token(w)
    inst = w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)
    host = state.get("lakebase_dns") or inst.read_write_dns
    dbname = state.get("database", config.LAKEBASE_DATABASE)
    user = state.get("admin_user") or w.current_user.me().user_name

    conn = psycopg2.connect(
        host=host,
        port=5432,
        dbname=dbname,
        user=user,
        password=token,
        sslmode="require",
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(f'GRANT CONNECT ON DATABASE {config.LAKEBASE_DATABASE} TO "{app_sp}";')
    cur.execute(f'GRANT USAGE ON SCHEMA public TO "{app_sp}";')
    cur.execute(f'GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO "{app_sp}";')
    cur.close()
    conn.close()
    print(json.dumps({"granted_app_sp": app_sp}, indent=2))


if __name__ == "__main__":
    main()
