# Dynamic Dispatch Control Tower

Real-time logistics demo on Databricks: drag-drop pickups on a live fleet map, assign routes via a Model Serving OR solver, and stream truck telemetry through ZeroBus → Lakeflow → Lakebase.

## Architecture

- **Interactive path (sub-second):** Databricks App → Model Serving → Lakebase `UPDATE`
- **Telemetry path (2–5s):** Fleet simulator → bronze Delta → serverless Lakeflow → Lakebase upsert

See [architecture.md](architecture.md) and [RUNBOOK.md](RUNBOOK.md).

## Repository layout

```
src/
  common/          # config, geo, Lakebase client, provisioning helpers
  solver/          # insertion heuristic + MLflow PyFunc
  pipeline/        # serverless Lakeflow telemetry pipeline
  jobs/            # setup, seed, deploy, simulator notebooks
  app/             # FastAPI backend + React/deck.gl frontend
lakebase_serving_poc/  # validated Serving→Lakebase connectivity POC (preserved)
resources/         # DAB bundle definitions
```

## Quick start

```bash
pip install -r requirements.txt
npm install && npm run build
databricks bundle deploy
databricks bundle run dispatch_setup
databricks bundle run dispatch_deploy_solver
```

Full steps: [RUNBOOK.md](RUNBOOK.md).
