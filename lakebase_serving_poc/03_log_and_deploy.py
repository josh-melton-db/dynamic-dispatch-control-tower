"""Step 3 — log the PyFunc to Unity Catalog and deploy the serving endpoint.

Secrets are injected into the endpoint via secret-scoped env vars; host/instance
metadata is injected as plain env vars. The served model authenticates as the
SP entirely from these env vars (see model.py).
"""
import mlflow
from mlflow.models import ModelSignature
from mlflow.types.schema import ColSpec, Schema
from databricks.sdk.service import serving

import config
import lib

w = lib.client()
state = lib.load_state()

# 1. Ensure the UC schema exists --------------------------------------------
try:
    w.schemas.create(name=config.UC_SCHEMA, catalog_name=config.UC_CATALOG)
    print(f"created schema {config.UC_CATALOG}.{config.UC_SCHEMA}")
except Exception as e:
    if "already exists" in str(e).lower() or "SCHEMA_ALREADY_EXISTS" in str(e):
        print(f"schema {config.UC_CATALOG}.{config.UC_SCHEMA} exists")
    else:
        raise

# 2. Log + register the model (models-from-code) -----------------------------
mlflow.set_tracking_uri("databricks")
mlflow.set_registry_uri("databricks-uc")
mlflow.set_experiment(f"/Users/{state['admin_user']}/solver-lakebase-poc")

signature = ModelSignature(
    inputs=Schema([ColSpec("string", "current_hex", required=False)]),
    outputs=Schema([ColSpec("string", "result")]),
)

with mlflow.start_run(run_name="lakebase-solver-probe") as run:
    info = mlflow.pyfunc.log_model(
        artifact_path="model",
        python_model="model.py",
        signature=signature,
        pip_requirements=[
            "mlflow",
            "databricks-sdk==0.114.0",
            "psycopg2-binary",
            "pandas",
        ],
        registered_model_name=config.MODEL_NAME,
    )
version = info.registered_model_version
print(f"registered {config.MODEL_NAME} version {version}")

# 3. Deploy / update the serving endpoint ------------------------------------
env = {
    "DATABRICKS_HOST_URL": state["workspace_host"],
    "LAKEBASE_HOST": state["lakebase_dns"],
    "LAKEBASE_DB": state["database"],
    "LAKEBASE_INSTANCE": state["lakebase_instance"],
    "SP_CLIENT_ID": f"{{{{secrets/{config.SECRET_SCOPE}/{config.SECRET_KEY_CLIENT_ID}}}}}",
    "SP_CLIENT_SECRET": f"{{{{secrets/{config.SECRET_SCOPE}/{config.SECRET_KEY_CLIENT_SECRET}}}}}",
}
served = serving.ServedEntityInput(
    entity_name=config.MODEL_NAME,
    entity_version=str(version),
    workload_size="Small",
    scale_to_zero_enabled=True,
    environment_vars=env,
)
cfg = serving.EndpointCoreConfigInput(name=config.ENDPOINT_NAME, served_entities=[served])

existing = {e.name for e in (w.serving_endpoints.list() or [])}
if config.ENDPOINT_NAME in existing:
    print(f"updating existing endpoint '{config.ENDPOINT_NAME}' ...")
    w.serving_endpoints.update_config_and_wait(
        name=config.ENDPOINT_NAME, served_entities=[served]
    )
else:
    print(f"creating endpoint '{config.ENDPOINT_NAME}' ...")
    w.serving_endpoints.create_and_wait(name=config.ENDPOINT_NAME, config=cfg)

lib.save_state(model_version=str(version))
print(f"endpoint '{config.ENDPOINT_NAME}' is READY")
