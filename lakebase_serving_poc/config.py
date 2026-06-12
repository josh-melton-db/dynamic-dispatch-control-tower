"""Shared configuration for the serving-to-Lakebase connectivity POC.

Every name is derived from PREFIX so the whole POC is namespaced and easy to
tear down. Override via environment variables if you need to run more than one
copy in the same workspace.
"""
import os

PREFIX = os.environ.get("POC_PREFIX", "solver-lakebase-poc")
_under = PREFIX.replace("-", "_")

# Identity
SP_DISPLAY_NAME = PREFIX

# Lakebase (dedicated provisioned instance, owned entirely by this POC)
LAKEBASE_INSTANCE = PREFIX
LAKEBASE_CAPACITY = os.environ.get("POC_CAPACITY", "CU_1")
DATABASE = os.environ.get("POC_DATABASE", "databricks_postgres")
TABLE = "truck_state"

# Secret scope that feeds the serving endpoint's env vars
SECRET_SCOPE = _under
SECRET_KEY_CLIENT_ID = "sp_client_id"
SECRET_KEY_CLIENT_SECRET = "sp_client_secret"

# Unity Catalog model + serving endpoint
UC_CATALOG = os.environ.get("POC_CATALOG", "demos")
UC_SCHEMA = os.environ.get("POC_SCHEMA", _under)
MODEL_NAME = f"{UC_CATALOG}.{UC_SCHEMA}.solver_lakebase_probe"
ENDPOINT_NAME = PREFIX

# Written by 01_provision.py for later steps to read (host + sp ids).
STATE_FILE = os.path.join(os.path.dirname(__file__), ".poc_state.json")
