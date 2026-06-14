# Dynamic Dispatch Control Tower — Final Architecture

## Overview

A real-time logistics control tower accelerator on Databricks. A React-based Databricks App shows a live map of a courier fleet. Operators queue new pickup packages on the map; a Model Serving endpoint hosting an OR solver assigns each pickup to the optimal truck within ~150ms, the route "snaps" on the map, and the truck diverts to the new stop on its next tick.

This repository is a practical production accelerator: it implements the core application, state, serving, route initialization, and telemetry patterns end to end. A production implementation can keep the same architecture while connecting enterprise order sources, vehicle telemetry feeds, identity controls, richer operational constraints, and road-network distance matrices where needed.

Two paths, two latency budgets:

- **Interactive path (sub-second):** App → Model Serving → Lakebase `UPDATE`. User-facing, must feel instant.
- **Telemetry path (seconds):** Simulator → ZeroBus-compatible ingest → Delta → SDP → Lakebase. Background firehose, 2–5s lag is fine.

Both paths converge on **Lakebase (managed Postgres)** as the single source of truth, which eliminates skew between what the UI shows and what the solver sees.

---

## Architecture Diagram

```
                       ┌─────────────────────────────────────────┐
                       │       Databricks App (React + FastAPI)  │
                       │                                         │
                       │   ┌─────────────┐    ┌──────────────┐   │
                       │   │  Deck.gl    │    │  FastAPI     │   │
                       │   │  Map UI     │◄──►│  Backend     │   │
                       │   └─────────────┘    └──────┬───────┘   │
                       └──────────▲──────────────────┼───────────┘
                                  │ poll (1–2s)      │ POST /predict
                                 │                  │ (queued pickup)
                                  │                  ▼
                                  │     ┌────────────────────────────┐
                                  │     │   Model Serving Endpoint   │
                                  │     │   ┌────────────────────┐   │
                                  │     │   │ PythonModel        │   │
                                  │     │   │  1. H3 hash        │   │
                                  │     │   │  2. Query Lakebase │◄──┼──┐
                                  │     │   │  3. Feasibility    │   │  │
                                  │     │   │  4. OR insertion   │   │  │
                                  │     │   │  5. Return assign  │   │  │
                                  │     │   └────────────────────┘   │  │
                                  │     └────────────┬───────────────┘  │
                                  │                  │ assigned_truck   │
                                  │                  ▼                  │
                                  │     ┌────────────────────────────┐  │
                                  └─────┤   Lakebase (Postgres)      │──┘
                                        │   • truck_locations        │
                                        │   • truck_routes           │
                                        │   • truck_state (hex)      │
                                        │   • routing_decisions      │
                                        └────────────▲───────────────┘
                                                     │ UPDATE manifest
                                                     │ (optimistic lock)
                                  ┌──────────────────┴────────────────────┐
                                  │   SDP Pipeline (micro-batch, ~2–5s)   │
                                  │   bronze_telemetry → silver (+H3)     │
                                  │     → Lakebase upsert                 │
                                  └──────────────────▲────────────────────┘
                                                     │
                                        ┌────────────┴───────────────┐
                                        │   ZeroBus Ingest           │
                                        │   (gRPC → Delta)           │
                                        └────────────▲───────────────┘
                                                     │ gps_ping JSON
                                ┌──────────────────┴────────────────────┐
                                │   Fleet Telemetry Source              │
                                │   • Reads or emits truck state        │
                                │   • Provides GPS pings                │
                                │   • Emits arrival events on waypoint  │
                                └───────────────────────────────────────┘
```

**Read the loop counter-clockwise from the user:** queue a pickup → solver decides → Lakebase updates → the telemetry source observes the new route manifest → truck diverts → telemetry pings flow back through the ZeroBus-compatible landing path → SDP → Lakebase → UI redraws.

---

## Components

### 1. Fleet Telemetry Source

- Production path: truck or driver-device telemetry emits `gps_ping` and `completion_event` records into the ingest layer.
- Accelerator path: a Python fleet simulator provides the same event contract for local development and solution validation. It polls Lakebase routes, advances GPS along the next waypoint, and emits pings plus arrival events.
- Lakebase is the operational source of truth for active routes. Telemetry producers do not need to know why a route changed; they observe the current route manifest and continue emitting movement state.

### 2. ZeroBus-Compatible Ingest → Delta

- Production path: a ZeroBus client writes `gps_ping` and `completion_event` payloads directly to a Bronze Delta table in Unity Catalog.
- Accelerator path: the telemetry producer uses the same Bronze table contract and can append directly to Delta when ZeroBus endpoint configuration is not present. That keeps the pipeline, schema, and Lakebase writer identical while simplifying development and validation.
- No Kafka, no Event Hubs to manage.

### 3. SDP Pipeline (Lakeflow Spark Declarative Pipelines)

- Standard micro-batch streaming (not RTM — Delta-backed telemetry ingest breaks the RTM continuum).
- Bronze → Silver: parse JSON, compute H3 hex index for each ping (`h3_longlatash3`).
- Silver → Lakebase: `foreachBatch` writer upserts into `truck_locations` and refreshes `truck_state` (which carries `current_hex` so the solver can do hex-based candidate lookup).
- Target end-to-end lag: 2–5 seconds. This is appropriate for background vehicle position and state refresh.
- The interactive pickup assignment path does not wait for this pipeline; it writes route changes directly to Lakebase for sub-second UX. The telemetry path catches the background movement/state stream up over the next few seconds.

### 4. Lakebase (Managed Postgres) — Single Source of Truth

Tables:

- `truck_locations` — `(truck_id PK, lat, lon, heading, speed, updated_at)`
- `truck_state` — `(truck_id PK, current_hex, total_capacity, remaining_capacity, shift_ends_at)` with an index on `current_hex`
- `truck_routes` — `(truck_id PK, route_array JSONB, version INT)` — version is the optimistic-lock token
- `delivery_requests` — scheduled delivery work initialized by the batch route plan
- `pickup_requests` — interactive pickup work queued from the app
- `routing_decisions` — append-only audit log of every solver assignment

Both the App (reads + writes) and the PythonModel (reads only) connect via `psycopg2` using OAuth credentials issued by Databricks. These are **two separate identities**: the App connects as its **auto-provisioned Databricks App service principal**, while the serving endpoint connects as a **dedicated, manually-created service principal** (Model Serving does not pass through the invoking user's identity, and its per-version auto-SP isn't stable enough to hold a Postgres grant). Each must be granted its own Lakebase Postgres role — the App SP with read+write, the endpoint SP with read (+write if it owns the optimistic-lock `UPDATE`). See the validated pattern in [`lakebase_serving_poc/`](lakebase_serving_poc/README.md).

### 5. Model Serving Endpoint (custom MLflow PyFunc)

`predict()` flow when an interactive drop arrives:

1. **Spatial hash** — convert payload lat/lon to H3 hex at resolution 8.
2. **Candidate lookup** — use an expanded H3 neighborhood over both current truck locations and planned route stop hexes to return nearby or route-adjacent trucks.
3. **State hydration** — pull those trucks' capacity, manifest, and current location in a single query.
4. **Feasibility filter** — simulate capacity across the ordered route. Deliveries free capacity; pickups consume capacity.
5. **Insertion heuristic** — for each remaining truck, evaluate every position in its existing route. Marginal cost: `Δ = d(prev, pickup) + d(pickup, next) − d(prev, next)`. The accelerator uses Haversine distance for a fast, dependency-light cost function. Production implementations that need road-realistic cost can replace this with a driving-distance or drive-time matrix. See [databricks-industry-solutions/routing](https://github.com/databricks-industry-solutions/routing) for an example pattern using driving distances instead of physical/geographic distance.
6. **Return** the winning `truck_id`, `insertion_index`, and the new ordered `route_array`.

Target: ~150ms p50.

**Validated:** the endpoint-to-Lakebase connection (identity, auth, live query) was proven end-to-end in [`lakebase_serving_poc/`](lakebase_serving_poc/README.md) — a deployed endpoint's `predict()` connected as its service principal and read `truck_state`. Non-negotiables that carry into this component: a **stable service principal** granted a Lakebase Postgres role (with the `workspace-access` entitlement), **M2M creds injected via secret-scoped env vars**, and **connection pooling in `load_context`** (cold connect ~157ms blows the budget; warmed queries are single-digit ms).

### 6. Databricks App (React + Deck.gl + FastAPI)

- Deck.gl renders `ScatterplotLayer` (trucks, packages) and `PathLayer` (routes) on a map base. WebGL means 60fps redraws are not a concern.
- FastAPI backend:
  - `GET /state` — polled every 1–2s by the UI, returns current `truck_locations` and `truck_routes` from Lakebase.
  - `POST /pickup` — receives queued pickup coordinates, calls Model Serving, then executes the optimistic `UPDATE` against Lakebase.

### 7. Batch Route Initialization

- Setup seeds trucks plus a pool of scheduled delivery requests for the accelerator. Production implementations would source this from order management, TMS, ERP, or another operational system.
- A setup-time OR-Tools CVRP initializes day-start `truck_routes` in Lakebase and sets `truck_state.remaining_capacity` from the planned load.
- The interactive solver is additive after that point: it inserts new pickups into the active plan without globally reshuffling committed stops.
- Production implementations typically replace the synthetic scheduled deliveries with orders from an operational system and can extend the batch solver with time windows, service times, skills, vehicle classes, depot constraints, and road-network cost matrices.

### 8. Concurrency Control

The App writes the assignment with a conditional update:

```sql
UPDATE truck_routes
SET route_array = $1, version = version + 1
WHERE truck_id = $2 AND version = $3;
```

If `rowcount = 0`, the truck's state changed between the solver running and the write landing — the App catches it and re-fires the request to Model Serving, which will now see updated capacity and pick the next-best truck. Round trip stays under ~200ms, invisible to the user.

---

## The Operating Loop, End To End

1. **t=0** — Setup has initialized optimized scheduled delivery routes. Telemetry is broadcasting GPS for trucks with active routes. SDP keeps `truck_locations` and `truck_state.current_hex` fresh in Lakebase. UI animates trucks moving along routes.
2. **t=1** — User queues a pickup on the map at (39.73, -104.99).
3. **t=1.05** — App POSTs `{pickup_id, lat, lon, size}` to Model Serving.
4. **t=1.15** — PythonModel hashes to hex `8926c6d…`, queries Lakebase for 5 candidate trucks, filters to 3 feasible, evaluates 12 insertion permutations, picks Truck 3 at index 2 (Δ = 3.2 min).
5. **t=1.20** — App receives the response and executes the conditional `UPDATE` against `truck_routes`.
6. **t=1.21** — UI's next poll cycle pulls the new `route_array`; Deck.gl redraws the path. The queued pickup marker snaps into the truck-colored route.
7. **t=2.5** — Simulator's next tick reads the new route, recomputes its vector, and the truck visibly turns toward the pickup.

---

## What This Architecture Proves

- **Databricks Apps** as an interactive operational surface, not a dashboard.
- **Model Serving** hosting non-trivial Python logic (OR solver + state hydration) with sub-second latency.
- **Lakebase** bridging analytical storage and OLTP, serving both reads and writes from the same surface that the streaming pipeline writes to.
- **ZeroBus-compatible ingest + SDP** handling unbounded telemetry without a message broker.
- **Unity Catalog** governing all of it — tables, model, app, and Lakebase under one permission model.

## Production Implementation Notes

This accelerator is intentionally close to production shape:

- Keep the split latency budgets. Direct app/serving writes are right for interactive route updates; streaming is right for telemetry state refresh.
- Use true ZeroBus ingest for production device or vehicle telemetry. The accelerator fallback appends directly to the same Bronze Delta table contract, so moving to ZeroBus preserves the downstream SDP and Lakebase writer.
- Replace accelerator-provided synthetic orders and simulated GPS with real operational order feeds and device/telematics feeds.
- Replace Haversine cost with drive-time or driving-distance matrices when route realism matters. The insertion and batch solver are structured so the cost function can be swapped without changing the app contract.
- Extend the solver constraints for production policy: time windows, service duration, driver hours, vehicle classes, skills/certifications, load compatibility, depot return rules, and customer priority.
- Add observability and operations around solver latency, dropped stops, assignment conflicts, and Lakebase write contention.

## Implementation Decisions

- **Telemetry uses micro-batch streaming.** ZeroBus-compatible ingest writes to Delta, so the telemetry sync is standard Lakeflow micro-batch with a seconds-level latency target. The interactive route update path bypasses streaming entirely because operators expect immediate response.
- **Lakebase is the operational state store.** The app and solver use Lakebase Postgres directly rather than Online Tables or Feature Serving. This supports low-latency reads and transactional writes against the same committed state.
- **Interactive updates use additive insertion.** The setup path initializes routes with a batch CVRP. During the day, each new pickup is inserted into an active route without globally reshuffling committed stops, which preserves operational stability and keeps latency low.

## Scale-Out Path

If row-lock contention on `truck_routes` becomes a real concern (high-density urban surges), evolve the write path to event sourcing: App pushes `RouteUpdateEvent` to a Kafka/Kinesis stream, a single Spark Streaming consumer serializes writes to Lakebase, conflicts get auto-routed back through Model Serving. No code change to the App or solver — only the write sink swaps.
