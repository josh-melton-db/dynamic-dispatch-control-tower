# Dynamic Dispatch Control Tower

Real-time logistics accelerator on Databricks: queue pickups on a live fleet map, assign routes via a Model Serving OR solver, and stream truck telemetry through ZeroBus → Lakeflow → Lakebase.

## Architecture

- **Interactive path (sub-second):** Databricks App → Model Serving → Lakebase `UPDATE`
- **Telemetry path (2–5s):** Fleet simulator → bronze Delta → serverless Lakeflow → Lakebase upsert

See [architecture.md](architecture.md) and [RUNBOOK.md](RUNBOOK.md).

## Repository layout

```
src/
  common/          # config, geo, Lakebase client, provisioning helpers
  solver/          # batch VRP, insertion heuristic + MLflow PyFunc
  pipeline/        # serverless Lakeflow telemetry pipeline
  jobs/            # setup, seed, deploy, simulator notebooks
  app/             # FastAPI backend + React/deck.gl frontend
resources/         # DAB bundle definitions
scripts/           # optional local provisioning and smoke tests
tests/
```

## Quick start

1. Authenticate: `databricks auth login`
2. Copy bundle variables for your workspace (see [RUNBOOK.md](RUNBOOK.md) — `lakebase_host`, `workspace_host`)
3. Build and deploy:

```bash
pip install -r requirements.txt
npm install && npm run build
databricks bundle validate
databricks bundle deploy
databricks bundle run dispatch_setup
databricks bundle run dispatch_deploy_solver
```

Full steps: [RUNBOOK.md](RUNBOOK.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
