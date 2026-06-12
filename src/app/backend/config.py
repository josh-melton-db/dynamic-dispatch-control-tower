import os

CATALOG = os.environ.get("DISPATCH_CATALOG", "demos")
SCHEMA = os.environ.get("DISPATCH_SCHEMA", "dynamic_dispatch")
LAKEBASE_INSTANCE = os.environ.get("DISPATCH_LAKEBASE_INSTANCE", "solver-lakebase-poc")
LAKEBASE_DB = os.environ.get("DISPATCH_LAKEBASE_DB", "databricks_postgres")
ENDPOINT_NAME = os.environ.get("DISPATCH_ENDPOINT", "dispatch-solver")
ALLOW_DEMO_FALLBACK = os.environ.get("ALLOW_DEMO_FALLBACK", "false").lower() == "true"
