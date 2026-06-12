"""Idempotent provisioning helpers — adapted from lakebase_serving_poc/lib.py."""
from __future__ import annotations

import json
import time
from pathlib import Path

from databricks.sdk import WorkspaceClient
from databricks.sdk.service import iam

from src.common import config


def _db():
    from databricks.sdk.service import database as db

    return db


def client() -> WorkspaceClient:
    return WorkspaceClient()


def save_state(**kw) -> dict:
    state = load_state()
    state.update(kw)
    path = Path(config.STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        json.dump(state, f, indent=2)
    return state


def load_state() -> dict:
    path = Path(config.STATE_FILE)
    if not path.exists():
        return {}
    with path.open() as f:
        return json.load(f)


def ensure_service_principal(
    w: WorkspaceClient, display_name: str
) -> iam.ServicePrincipal:
    want = "workspace-access"
    sp = None
    for found in w.service_principals.list(filter=f'displayName eq "{display_name}"'):
        sp = found
        break
    if sp is None:
        sp = w.service_principals.create(
            display_name=display_name,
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
    resp = w.service_principal_secrets_proxy.create(service_principal_id=sp_numeric_id)
    return resp.id, resp.secret


def ensure_secret_scope(w: WorkspaceClient, scope: str) -> None:
    existing = {s.name for s in (w.secrets.list_scopes() or [])}
    if scope not in existing:
        w.secrets.create_scope(scope=scope)


def put_secret(w: WorkspaceClient, scope: str, key: str, value: str) -> None:
    w.secrets.put_secret(scope=scope, key=key, string_value=value)


def ensure_instance(w: WorkspaceClient):
    db = _db()
    try:
        return w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)
    except Exception:
        pass
    w.database.create_database_instance(
        db.DatabaseInstance(
            name=config.LAKEBASE_INSTANCE, capacity=config.LAKEBASE_CAPACITY
        )
    )
    return w.database.get_database_instance(name=config.LAKEBASE_INSTANCE)


def wait_available(w: WorkspaceClient, timeout_s: int = 900):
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


def ensure_pg_role_for_sp(w: WorkspaceClient, sp_application_id: str) -> None:
    existing = {
        r.name
        for r in w.database.list_database_instance_roles(
            instance_name=config.LAKEBASE_INSTANCE
        )
    }
    if sp_application_id in existing:
        return
    db = _db()
    w.database.create_database_instance_role(
        instance_name=config.LAKEBASE_INSTANCE,
        database_instance_role=db.DatabaseInstanceRole(
            name=sp_application_id,
            identity_type=db.DatabaseInstanceRoleIdentityType.SERVICE_PRINCIPAL,
        ),
    )


def lakebase_token(w: WorkspaceClient) -> str:
    cred = w.database.generate_database_credential(
        instance_names=[config.LAKEBASE_INSTANCE]
    )
    return cred.token
