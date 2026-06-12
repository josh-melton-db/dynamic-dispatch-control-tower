# Databricks notebook source
# MAGIC %md
# MAGIC # 02 — Provision solver SP, secret scope, and Lakebase roles

# COMMAND ----------

import json
import sys
from pathlib import Path

_nb = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
repo_root = Path("/Workspace" + _nb).parents[2]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from src.common import config
from src.common import provision as prov

dbutils.widgets.text("catalog", config.CATALOG)
dbutils.widgets.text("schema", config.SCHEMA)
dbutils.widgets.text("lakebase_instance", config.LAKEBASE_INSTANCE)

w = prov.client()
me = w.current_user.me()

solver_sp = prov.ensure_service_principal(w, config.SOLVER_SP_DISPLAY_NAME)
prov.ensure_secret_scope(w, config.SOLVER_SECRET_SCOPE)

state = prov.load_state()
if state.get("solver_sp_client_secret"):
    client_secret = state["solver_sp_client_secret"]
else:
    _, client_secret = prov.create_sp_oauth_secret(w, solver_sp.id)

prov.put_secret(w, config.SOLVER_SECRET_SCOPE, "sp_client_id", solver_sp.application_id)
prov.put_secret(w, config.SOLVER_SECRET_SCOPE, "sp_client_secret", client_secret)

inst = prov.ensure_instance(w)
if "AVAILABLE" not in str(inst.state):
    inst = prov.wait_available(w)

prov.ensure_pg_role_for_sp(w, solver_sp.application_id)

prov.save_state(
    workspace_host=w.config.host,
    admin_user=me.user_name,
    solver_sp_id=solver_sp.id,
    solver_sp_application_id=solver_sp.application_id,
    solver_sp_client_secret=client_secret,
    lakebase_instance=config.LAKEBASE_INSTANCE,
    lakebase_dns=inst.read_write_dns,
    database=config.LAKEBASE_DATABASE,
)

print(json.dumps({"solver_sp": solver_sp.application_id, "lakebase_dns": inst.read_write_dns}, indent=2))
