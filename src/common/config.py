"""Project-wide configuration. Override via environment variables or DAB bundle vars."""
from __future__ import annotations

import os

# Databricks / UC
CATALOG = os.environ.get("DISPATCH_CATALOG", "demos")
SCHEMA = os.environ.get("DISPATCH_SCHEMA", "dynamic_dispatch")
UC_SCHEMA_FQN = f"{CATALOG}.{SCHEMA}"

# Lakebase (provisioned instance — reuse POC instance name if already provisioned)
LAKEBASE_INSTANCE = os.environ.get("DISPATCH_LAKEBASE_INSTANCE", "solver-lakebase-poc")
LAKEBASE_DATABASE = os.environ.get("DISPATCH_LAKEBASE_DB", "databricks_postgres")
LAKEBASE_CAPACITY = os.environ.get("DISPATCH_LAKEBASE_CAPACITY", "CU_1")

# Service principals
SOLVER_SP_DISPLAY_NAME = os.environ.get("DISPATCH_SOLVER_SP", "dispatch-solver-sp")
APP_SP_DISPLAY_NAME = os.environ.get("DISPATCH_APP_SP", "dispatch-app-sp")

# Secret scopes
SOLVER_SECRET_SCOPE = os.environ.get("DISPATCH_SOLVER_SECRET_SCOPE", "dispatch_solver")
APP_SECRET_SCOPE = os.environ.get("DISPATCH_APP_SECRET_SCOPE", "dispatch_app")

# Model Serving
MODEL_NAME = f"{UC_SCHEMA_FQN}.dispatch_solver"
ENDPOINT_NAME = os.environ.get("DISPATCH_ENDPOINT", "dispatch-solver")

# Databricks App
APP_NAME = os.environ.get("DISPATCH_APP_NAME", "dispatch-control-tower")

# Delta tables (ZeroBus targets)
BRONZE_TELEMETRY_TABLE = f"{UC_SCHEMA_FQN}.bronze_telemetry_events"
BRONZE_AUDIT_TABLE = f"{UC_SCHEMA_FQN}.bronze_routing_audit_events"
SILVER_TELEMETRY_TABLE = f"{UC_SCHEMA_FQN}.silver_telemetry_events"

# Demo geography — Denver metro bounding box
DEMO_CENTER_LAT = 39.7392
DEMO_CENTER_LON = -104.9903
DEMO_LAT_MIN = 39.65
DEMO_LAT_MAX = 39.82
DEMO_LON_MIN = -105.12
DEMO_LON_MAX = -104.85
DEMO_TRUCK_COUNT = int(os.environ.get("DISPATCH_TRUCK_COUNT", "50"))
H3_RESOLUTION = 8

# Simulator
SIM_TICK_SECONDS = float(os.environ.get("DISPATCH_SIM_TICK", "1.5"))
SIM_SPEED_MPS = 13.4  # ~30 mph

# State file for local provisioning scripts
STATE_FILE = os.environ.get(
    "DISPATCH_STATE_FILE",
    os.path.join(os.path.dirname(__file__), "..", "..", ".dispatch_state.json"),
)
