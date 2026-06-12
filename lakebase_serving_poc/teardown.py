"""Delete everything the POC created. Safe to run repeatedly."""
import config
import lib

w = lib.client()
state = lib.load_state()

# Serving endpoint
try:
    w.serving_endpoints.delete(name=config.ENDPOINT_NAME)
    print(f"deleted endpoint {config.ENDPOINT_NAME}")
except Exception as e:
    print(f"endpoint: {e}")

# Registered model (delete all versions first, then the model)
try:
    for mv in w.model_versions.list(full_name=config.MODEL_NAME):
        w.model_versions.delete(full_name=config.MODEL_NAME, version=mv.version)
    w.registered_models.delete(full_name=config.MODEL_NAME)
    print(f"deleted model {config.MODEL_NAME}")
except Exception as e:
    print(f"model: {e}")

# Lakebase instance
try:
    w.database.delete_database_instance(name=config.LAKEBASE_INSTANCE, purge=True)
    print(f"deleted lakebase instance {config.LAKEBASE_INSTANCE}")
except Exception as e:
    print(f"instance: {e}")

# Secret scope
try:
    w.secrets.delete_scope(scope=config.SECRET_SCOPE)
    print(f"deleted secret scope {config.SECRET_SCOPE}")
except Exception as e:
    print(f"scope: {e}")

# Service principal
try:
    if state.get("sp_id"):
        w.service_principals.delete(id=state["sp_id"])
        print(f"deleted service principal {state['sp_id']}")
except Exception as e:
    print(f"sp: {e}")

print("teardown complete (UC schema demos.solver_lakebase_poc left in place)")
