"""Reusable helpers for the serving-to-Lakebase POC.

These functions are deliberately idempotent: re-running any step should
converge rather than error, so the POC doubles as a setup recipe for the demo.
"""
from __future__ import annotations

import json
import time
from typing import Optional

from databricks.sdk import WorkspaceClient
from databricks.sdk.service import database as db
from databricks.sdk.service import iam

import config


def client() -> WorkspaceClient:
    return WorkspaceClient()


# ----------------------------------------------------------------------------
# State passed between steps
# ----------------------------------------------------------------------------
def save_state(**kw) -> dict:
    state = load_state()
    state.update(kw)
    with open(config.STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)
    return state


def load_state() -> dict:
    try:
        with open(config.STATE_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


# ----------------------------------------------------------------------------
# Service principal + OAuth secret (workspace-level)
# ----------------------------------------------------------------------------
def ensure_service_principal(w: WorkspaceClient) -> iam.ServicePrincipal:
    """Find-or-create the SP and guarantee it has the workspace-access
    entitlement (required to call workspace APIs such as the Lakebase
    database-credential endpoint from M2M OAuth)."""
    want = "workspace-access"
    sp = None
    for found in w.service_principals.list(filter=f'displayName eq "{config.SP_DISPLAY_NAME}"'):
        sp = found
        break
    if sp is None:
        sp = w.service_principals.create(
            display_name=config.SP_DISPLAY_NAME,
            entitlements=[iam.ComplexValue(value=want)],
        )
    have = {e.value for e in (sp.entitlements or [])}
    if want not in have:
        w.service_principals.update(
            id=sp.id,
            display_name=sp.display_name,
            application_id=sp.application_id,
            entitlements=[iam.ComplexValue(value=want)],
        )
        sp = w.service_principals.get(id=sp.id)
    return sp


def create_sp_oauth_secret(w: WorkspaceClient, sp_numeric_id: str) -> tuple[str, str]:
    """Mint a workspace-level OAuth (M2M) secret for the SP. Returns (id, secret)."""
    resp = w.service_principal_secrets_proxy.create(service_principal_id=sp_numeric_id)
    return resp.id, resp.secret


# ----------------------------------------------------------------------------
# Secret scope
# ----------------------------------------------------------------------------
def ensure_secret_scope(w: WorkspaceClient, scope: str) -> None:
    existing = {s.name for s in (w.secrets.list_scopes() or [])}
    if scope not in existing:
        w.secrets.create_scope(scope=scope)


def put_secret(w: WorkspaceClient, scope: str, key: str, value: str) -> None:
    w.secrets.put_secret(scope=scope, key=key, string_value=value)


# ----------------------------------------------------------------------------
# Lakebase instance lifecycle
# ----------------------------------------------------------------------------
def ensure_instance(w: WorkspaceClient) -> db.DatabaseInstance:
    try:
        inst = w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)
        return inst
    except Exception:
        pass
    w.database.create_database_instance(
        db.DatabaseInstance(name=config.LAKEBASE_INSTANCE, capacity=config.LAKEBASE_CAPACITY)
    )
    return w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)


def wait_available(w: WorkspaceClient, timeout_s: int = 900) -> db.DatabaseInstance:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        inst = w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)
        state = str(inst.state)
        if "AVAILABLE" in state:
            return inst
        if "FAILED" in state or "DELET" in state:
            raise RuntimeError(f"instance entered {state}")
        time.sleep(15)
    raise TimeoutError("instance did not become AVAILABLE in time")


# ----------------------------------------------------------------------------
# Register the SP as a Postgres role on the instance
# ----------------------------------------------------------------------------
def ensure_pg_role_for_sp(w: WorkspaceClient, sp_application_id: str) -> None:
    """Register the SP's application id as a Postgres login role on the instance.

    Idempotent: skips if the role already exists.
    """
    existing = {r.name for r in w.database.list_database_instance_roles(instance_name=config.LAKEBASE_INSTANCE)}
    if sp_application_id in existing:
        return
    w.database.create_database_instance_role(
        instance_name=config.LAKEBASE_INSTANCE,
        database_instance_role=db.DatabaseInstanceRole(
            name=sp_application_id,
            identity_type=db.DatabaseInstanceRoleIdentityType.SERVICE_PRINCIPAL,
        ),
    )


# ----------------------------------------------------------------------------
# Short-lived Postgres credential (OAuth token used as the password)
# ----------------------------------------------------------------------------
def lakebase_token(w: WorkspaceClient) -> str:
    cred = w.database.generate_database_credential(instance_names=[config.LAKEBASE_INSTANCE])
    return cred.token
