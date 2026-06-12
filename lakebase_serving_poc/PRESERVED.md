# POC Preserved

This directory remains the **validated reference** for Model Serving → Lakebase connectivity (2026-06-07).

The full demo extracts reusable patterns into:

- `src/common/lakebase_client.py` — pooled `psycopg2` + OAuth reconnect
- `src/common/provision.py` — idempotent SP / Lakebase / secret scope helpers
- `src/solver/model.py` — production dispatch solver (extends POC auth pattern)

**Do not delete this POC** until the new solver endpoint is validated end-to-end.
Run the original scripts here to regression-test serving connectivity independently.
