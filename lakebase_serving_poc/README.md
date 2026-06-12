# Serving → Lakebase connectivity POC

**Question this answers:** can a Model Serving endpoint (the VRP solver) open a
direct connection to a Lakebase Postgres table from inside `predict()`, and
**what identity** does it use to do so?

**Answer (validated end-to-end on 2026-06-07):** yes. The endpoint does **not**
get the invoking user's credentials and does **not** use Feature Store. It runs
as a **service principal**, authenticates with M2M OAuth creds injected as
secret-scoped env vars, mints a short-lived Lakebase credential, and connects
with `psycopg2`. Proof: the deployed endpoint returned
`connected_as = 7ae7ab32-…` — the **SP's application id**, not a user — while
reading `truck_state`.

```
invoker ──POST──▶ Serving endpoint (runs AS the service principal)
                     │  env vars (from secret scope): SP_CLIENT_ID/SECRET, host, instance
                     │  load_context: WorkspaceClient(M2M OAuth)
                     │  predict():  generate_database_credential() ─▶ token
                     ▼
                  Lakebase Postgres  ◀── psycopg2(user=<sp app id>, password=token, ssl=require)
                     │  SELECT ... FROM public.truck_state
```

## Why a dedicated service principal

- Model Serving has **no on-behalf-of-user** auth for arbitrary resources (only
  SQL/files/Genie, from Apps) — so the user's identity never reaches `predict()`.
- Automatic-auth passthrough provisions a **per-model-version** SP, but Lakebase
  Postgres is **not** a passthrough resource type, and a per-version SP would
  need re-granting the Postgres role on every redeploy.
- A **stable, dedicated SP** is granted the Postgres role once and reused across
  versions. That is what this POC sets up.

## Prerequisites

- Databricks CLI auth to the target workspace (`databricks auth login`), with
  **workspace admin** (needed to create the SP, mint its secret, and grant the
  Postgres role).
- A Python with the stdlib `_lzma` module (python.org or Homebrew builds — a
  pyenv build without liblzma will break the mlflow import).
- An accessible UC catalog (the POC defaults to `demos`; override `POC_CATALOG`).

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run order

| Step | Script | What it does |
|------|--------|--------------|
| 1 | `01_provision.py` | Create SP (+ `workspace-access` entitlement) + OAuth secret; secret scope; **dedicated** provisioned Lakebase instance; register SP as a Postgres role. Writes `.poc_state.json`. |
| 2 | `02_seed_and_grant.py` | As admin, create `public.truck_state` + sample rows; `GRANT CONNECT/USAGE + SELECT,UPDATE` to the SP role. |
| – | `verify_sp_path.py` | Pre-flight: reproduce the auth path locally using **only** the SP creds (no user identity). |
| 3 | `03_log_and_deploy.py` | Log `model.py` as an MLflow PyFunc to UC (with signature); deploy the serving endpoint with secret-scoped env vars. |
| 4 | `04_invoke.py` | Invoke the endpoint; confirm it read Lakebase as the SP. |
| – | `teardown.py` | Delete endpoint, model, Lakebase instance, scope, SP. |

```bash
cd lakebase_serving_poc
.venv/bin/python 01_provision.py
.venv/bin/python 02_seed_and_grant.py
.venv/bin/python verify_sp_path.py      # optional sanity check
.venv/bin/python 03_log_and_deploy.py
.venv/bin/python 04_invoke.py
```

All scripts are idempotent. Names derive from `POC_PREFIX` (default
`solver-lakebase-poc`); override env vars in `config.py` to run parallel copies.

## What the demo build must carry over (non-negotiables)

1. **Stable service principal**, granted a Lakebase Postgres role once
   (`create_database_instance_role` + in-Postgres `GRANT`). The SP needs the
   `workspace-access` entitlement or `generate_database_credential` returns 403.
2. **SP creds injected via secret-scoped env vars** (`{{secrets/scope/key}}`),
   not baked into the model.
3. **Connection pooling** in `load_context` — cold `psycopg2.connect` was ~157ms
   (would blow the ~150ms budget); a warm session answers in single-digit ms. A
   live session survives token expiry; reconnect with a freshly minted token.
4. **Endpoint creator must be able to read the secret scope** (auto-satisfied
   here since the admin creates both).

## Gotchas hit while building this (so the demo doesn't re-hit them)

- Fresh SPs have **no entitlements** → SCIM/`generate_database_credential` 403
  until `workspace-access` is added (`lib.ensure_service_principal` does this).
- UC model registration **requires a signature**; the model returns JSON strings
  so the signature is clean (`string` in / `string` out).
- UC artifact upload needs **`boto3`** locally (S3-backed workspace).
- `main` catalog isn't available in this workspace — used `demos`.
- The SP OAuth **secret is only shown once**; it's saved to `.poc_state.json`
  and the secret scope. `.poc_state.json` contains a live secret — do not commit.

## Files

- `config.py` — all names/derivations.
- `lib.py` — idempotent SDK helpers (SP, secret, scope, instance, role, token).
- `model.py` — the served PyFunc (the actual proof lives in `predict`).
- `.poc_state.json` — written by step 1; carries host/SP ids/secret for later
  steps. **Secret-bearing; gitignored.**
