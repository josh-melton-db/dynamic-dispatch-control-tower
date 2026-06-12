"""Step 1 — provision identity + Lakebase control-plane resources.

Idempotent. Creates:
  - a dedicated service principal + workspace OAuth secret
  - a secret scope holding the SP client id/secret
  - a dedicated provisioned Lakebase instance (waits until AVAILABLE)
  - a Postgres login role on that instance mapped to the SP

Writes .poc_state.json for later steps.
"""
import sys

import config
import lib

w = lib.client()
me = w.current_user.me()
print(f"running as: {me.user_name}")

# 1. Service principal -------------------------------------------------------
sp = lib.ensure_service_principal(w)
print(f"service principal: display={sp.display_name} app_id={sp.application_id} id={sp.id}")

# 2. OAuth secret (only mintable once; reuse stored value if present) --------
state = lib.load_state()
if state.get("sp_client_secret"):
    client_secret = state["sp_client_secret"]
    print("reusing previously minted SP secret from state")
else:
    secret_id, client_secret = lib.create_sp_oauth_secret(w, sp.id)
    print(f"minted SP OAuth secret id={secret_id}")

# 3. Secret scope ------------------------------------------------------------
lib.ensure_secret_scope(w, config.SECRET_SCOPE)
lib.put_secret(w, config.SECRET_SCOPE, config.SECRET_KEY_CLIENT_ID, sp.application_id)
lib.put_secret(w, config.SECRET_SCOPE, config.SECRET_KEY_CLIENT_SECRET, client_secret)
print(f"secret scope '{config.SECRET_SCOPE}' populated")

# 4. Lakebase instance -------------------------------------------------------
inst = lib.ensure_instance(w)
print(f"lakebase instance '{config.LAKEBASE_INSTANCE}' state={inst.state} ... waiting")
inst = lib.wait_available(w)
print(f"lakebase AVAILABLE: dns={inst.read_write_dns} pg={inst.pg_version}")

# 5. Postgres role for the SP ------------------------------------------------
lib.ensure_pg_role_for_sp(w, sp.application_id)
print(f"postgres role registered for SP app_id={sp.application_id}")

lib.save_state(
    workspace_host=w.config.host,
    admin_user=me.user_name,
    sp_id=sp.id,
    sp_application_id=sp.application_id,
    sp_client_secret=client_secret,
    lakebase_instance=config.LAKEBASE_INSTANCE,
    lakebase_dns=inst.read_write_dns,
    database=config.DATABASE,
)
print("state saved ->", config.STATE_FILE)
