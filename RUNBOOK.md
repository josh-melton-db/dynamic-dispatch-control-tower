# Dynamic Dispatch — Runbook

## Prerequisites

- Databricks workspace with Unity Catalog, serverless, Model Serving, Lakeflow SDP, and Lakebase
- CLI authenticated: `databricks auth login`
- Python 3.11+ venv with `pip install -r requirements.txt`
- Node 20+ for frontend build
- Optional: `VITE_MAPBOX_TOKEN` for map tiles

## 1. Deploy bundle resources

```bash
databricks bundle validate
databricks bundle deploy
```

## 2. Bootstrap data and identities

```bash
databricks bundle run dispatch_setup
```

This creates UC bronze tables, provisions the solver service principal + secret scope, seeds Lakebase with 50 trucks, and grants the solver SP `SELECT` on operational tables.
It also runs a setup-time batch CVRP to initialize optimized scheduled delivery routes in Lakebase.

## 3. Deploy the solver endpoint

```bash
databricks bundle run dispatch_deploy_solver
```

## 4. Start telemetry pipeline

```bash
databricks bundle run dispatch_telemetry_pipeline   # if pipeline resource key matches
# Or start the pipeline from the workspace UI: "[dev] Dispatch Telemetry Pipeline"
```

Set pipeline configuration `dispatch.lakebase_host` to the Lakebase DNS from `.dispatch_state.json`.

## 5. Start fleet simulator

```bash
databricks bundle run dispatch_simulator
```

The simulator polls Lakebase routes, advances trucks, and appends `gps_ping` / `completion_event` rows to `demos.dynamic_dispatch.bronze_telemetry_events` (ZeroBus-compatible landing zone). Configure `ZEROBUS_REST_ENDPOINT` + `ZEROBUS_TARGET_TABLE` to use ZeroBus REST instead.

## 6. Build and deploy the app

```bash
npm install
npm run build
databricks bundle deploy
databricks bundle run dispatch_control_tower
python scripts/grant_app_lakebase.py --app-name dispatch-tower-dev
```

Set `LAKEBASE_HOST` in `app.yaml` env to the Lakebase DNS host.

## 7. Demo loop

1. Open the Databricks App URL.
2. Trucks animate as the simulator + pipeline refresh Lakebase every few seconds.
3. Click the map to queue one or more pickups.
4. App calls Model Serving → commits optimistic `UPDATE` on `truck_routes`.
5. Next simulator tick reads the new route; truck diverts on the map.

## Validation checklist

```bash
python -m pytest tests/ -q
curl http://localhost:8000/api/health          # local backend
curl http://localhost:8000/api/state
```

- [ ] Solver endpoint returns assignment JSON for a Denver-area pickup
- [ ] `truck_routes.version` increments on successful commit
- [ ] Bronze telemetry rows appear after simulator ticks
- [ ] Lakeflow pipeline updates `truck_locations` / `truck_state.current_hex`
- [ ] App map shows route snap within ~2s of assignment

## Cleanup

- Stop simulator job and continuous pipeline
- `lakebase_serving_poc/teardown.py` can remove the shared Lakebase instance if no longer needed
- `databricks bundle destroy`

## Architecture notes

- **Interactive path:** App → Model Serving → Lakebase `UPDATE` (sub-second)
- **Telemetry path:** Simulator → bronze Delta → Lakeflow `@dp.foreach_batch_sink` → Lakebase (2–5s)
- **POC preserved:** see `lakebase_serving_poc/PRESERVED.md`
