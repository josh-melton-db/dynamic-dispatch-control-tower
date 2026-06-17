# Databricks notebook source
# MAGIC %md
# MAGIC # 04 — Log and deploy dispatch solver to Model Serving

# COMMAND ----------

import json
import sys
from pathlib import Path

import mlflow
from mlflow.models import ModelSignature
from mlflow.types.schema import ColSpec, Schema
from databricks.sdk.service import serving

_nb = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
repo_root = Path("/Workspace" + _nb).parents[2]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from src.common import config
from src.common import provision as prov

dbutils.widgets.text("catalog", config.CATALOG)
dbutils.widgets.text("schema", config.SCHEMA)
dbutils.widgets.text("lakebase_instance", config.LAKEBASE_INSTANCE)
dbutils.widgets.text("endpoint_name", config.ENDPOINT_NAME)

state = prov.load_state()
w = prov.client()

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {config.UC_SCHEMA_FQN}")

mlflow.set_tracking_uri("databricks")
mlflow.set_registry_uri("databricks-uc")
mlflow.set_experiment(f"/Users/{state['admin_user']}/dispatch-solver")

signature = ModelSignature(
    inputs=Schema([
        ColSpec("string", "pickup_id"),
        ColSpec("double", "lat"),
        ColSpec("double", "lon"),
        ColSpec("long", "size_units", required=False),
    ]),
    outputs=Schema([ColSpec("string", "result")]),
)

model_path = str(repo_root / "src" / "solver" / "model.py")

with mlflow.start_run(run_name="dispatch-solver") as run:
    info = mlflow.pyfunc.log_model(
        artifact_path="model",
        python_model=model_path,
        code_paths=[str(repo_root / "src")],
        signature=signature,
        pip_requirements=[
            "mlflow",
            "databricks-sdk>=0.114.0",
            "psycopg2-binary",
            "pandas",
            "h3",
        ],
        registered_model_name=config.MODEL_NAME,
    )

version = info.registered_model_version
endpoint_name = dbutils.widgets.get("endpoint_name")

env = {
    "DATABRICKS_HOST_URL": state["workspace_host"],
    "LAKEBASE_HOST": state["lakebase_dns"],
    "LAKEBASE_DB": state["database"],
    "LAKEBASE_INSTANCE": state["lakebase_instance"],
    "SP_CLIENT_ID": f"{{{{secrets/{config.SOLVER_SECRET_SCOPE}/sp_client_id}}}}",
    "SP_CLIENT_SECRET": f"{{{{secrets/{config.SOLVER_SECRET_SCOPE}/sp_client_secret}}}}",
}

served = serving.ServedEntityInput(
    entity_name=config.MODEL_NAME,
    entity_version=str(version),
    workload_size="Small",
    scale_to_zero_enabled=True,
    environment_vars=env,
)

existing = {e.name for e in (w.serving_endpoints.list() or [])}
if endpoint_name in existing:
    w.serving_endpoints.update_config_and_wait(name=endpoint_name, served_entities=[served])
else:
    w.serving_endpoints.create_and_wait(
        name=endpoint_name,
        config=serving.EndpointCoreConfigInput(name=endpoint_name, served_entities=[served]),
    )

print(json.dumps({"model": config.MODEL_NAME, "version": version, "endpoint": endpoint_name}, indent=2))
