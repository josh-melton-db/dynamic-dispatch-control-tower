# Dynamic Dispatch Control Tower — Final Architecture

## Overview

A real-time logistics control tower demo on Databricks. A React-based Databricks App shows a live map of a simulated courier fleet. Operators drag new pickup packages onto the map; a Model Serving endpoint hosting an OR solver assigns each pickup to the optimal truck within ~150ms, the route "snaps" on the map, and the simulated truck diverts to the new stop on its next tick.

Two paths, two latency budgets:

- **Interactive path (sub-second):** App → Model Serving → Lakebase `UPDATE`. User-facing, must feel instant.
- **Telemetry path (seconds):** Simulator → ZeroBus → Delta → SDP → Lakebase. Background firehose, 2–5s lag is fine.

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
                                  │                  │ (drag-drop event)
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
                                  │   Fleet Simulator (Python loop)       │
                                  │   • Reads truck_routes from Lakebase  │
                                  │   • Interpolates GPS along vectors    │
                                  │   • Emits ping per truck per tick     │
                                  │   • Emits arrival events on waypoint  │
                                  └───────────────────────────────────────┘
```

**Read the loop counter-clockwise from the user:** drop a pin → solver decides → Lakebase updates → simulator sees the new manifest on its next tick → truck diverts → telemetry pings flow back through ZeroBus → SDP → Lakebase → UI redraws.

---

## Components

### 1. Fleet Simulator (background Python process)

- Runs a `while True` loop with a 1–2s tick.
- Each tick, per truck: query Lakebase for `current_route_array`, advance GPS along the vector toward the next waypoint, push a `gps_ping` JSON to ZeroBus.
- On waypoint arrival (within ~10m), push a `completion_event` and pop the stop off the array.
- Lakebase is the simulator's source of truth. It does not know or care that a user dropped a package — it just notices the route array changed and steers accordingly.

### 2. ZeroBus Ingest → Delta

- gRPC client in the simulator writes `gps_ping` and `completion_event` payloads directly to a Bronze Delta table in Unity Catalog.
- No Kafka, no Event Hubs to manage.

### 3. SDP Pipeline (Lakeflow Spark Declarative Pipelines)

- Standard micro-batch streaming (not RTM — ZeroBus → Delta breaks the RTM continuum).
- Bronze → Silver: parse JSON, compute H3 hex index for each ping (`h3_longlatash3`).
- Silver → Lakebase: `foreachBatch` writer upserts into `truck_locations` and refreshes `truck_state` (which carries `current_hex` so the solver can do hex-based candidate lookup).
- Target end-to-end lag: 2–5 seconds. Acceptable for a city map.

### 4. Lakebase (Managed Postgres) — Single Source of Truth

Tables:

- `truck_locations` — `(truck_id PK, lat, lon, heading, speed, updated_at)`
- `truck_state` — `(truck_id PK, current_hex, remaining_capacity, shift_ends_at)` with an index on `current_hex`
- `truck_routes` — `(truck_id PK, route_array JSONB, version INT)` — version is the optimistic-lock token
- `routing_decisions` — append-only audit log of every solver assignment

Both the App (reads + writes) and the PythonModel (reads only) connect via `psycopg2` using OAuth credentials issued by Databricks. These are **two separate identities**: the App connects as its **auto-provisioned Databricks App service principal**, while the serving endpoint connects as a **dedicated, manually-created service principal** (Model Serving does not pass through the invoking user's identity, and its per-version auto-SP isn't stable enough to hold a Postgres grant). Each must be granted its own Lakebase Postgres role — the App SP with read+write, the endpoint SP with read (+write if it owns the optimistic-lock `UPDATE`). See the validated pattern in [`lakebase_serving_poc/`](lakebase_serving_poc/README.md).

### 5. Model Serving Endpoint (custom MLflow PyFunc)

`predict()` flow when an interactive drop arrives:

1. **Spatial hash** — convert payload lat/lon to H3 hex at resolution 8.
2. **Candidate lookup** — `SELECT truck_id FROM truck_state WHERE current_hex IN (?, neighbors...)` returns N nearby trucks.
3. **State hydration** — pull those trucks' capacity, manifest, and current location in a single query.
4. **Feasibility filter** — drop trucks that fail capacity or shift-time constraints.
5. **Insertion heuristic** — for each remaining truck, evaluate every position in its existing route. Marginal cost: `Δ = d(prev, pickup) + d(pickup, next) − d(prev, next)`. Use Haversine distance (no live road-network calls — adds latency and dependencies for no demo benefit).
6. **Return** the winning `truck_id`, `insertion_index`, and the new ordered `route_array`.

Target: ~150ms p50.

**Validated:** the endpoint-to-Lakebase connection (identity, auth, live query) was proven end-to-end in [`lakebase_serving_poc/`](lakebase_serving_poc/README.md) — a deployed endpoint's `predict()` connected as its service principal and read `truck_state`. Non-negotiables that carry into this component: a **stable service principal** granted a Lakebase Postgres role (with the `workspace-access` entitlement), **M2M creds injected via secret-scoped env vars**, and **connection pooling in `load_context`** (cold connect ~157ms blows the budget; warmed queries are single-digit ms).

### 6. Databricks App (React + Deck.gl + FastAPI)

- Deck.gl renders `ScatterplotLayer` (trucks, packages) and `PathLayer` (routes) on a Mapbox base. WebGL means 60fps redraws are not a concern.
- FastAPI backend:
  - `GET /state` — polled every 1–2s by the UI, returns current `truck_locations` and `truck_routes` from Lakebase.
  - `POST /pickup` — receives drag-drop coordinates, calls Model Serving, then executes the optimistic `UPDATE` against Lakebase.

### 7. Concurrency Control

The App writes the assignment with a conditional update:

```sql
UPDATE truck_routes
SET route_array = $1, version = version + 1
WHERE truck_id = $2 AND version = $3;
```

If `rowcount = 0`, the truck's state changed between the solver running and the write landing — the App catches it and re-fires the request to Model Serving, which will now see updated capacity and pick the next-best truck. Round trip stays under ~200ms, invisible to the user.

---

## The Demo Loop, End to End

1. **t=0** — Simulator is broadcasting GPS for 50 trucks. SDP keeps `truck_locations` and `truck_state.current_hex` fresh in Lakebase. UI animates trucks moving along routes.
2. **t=1** — User drags a package onto the map at (39.73, -104.99).
3. **t=1.05** — App POSTs `{pickup_id, lat, lon, size}` to Model Serving.
4. **t=1.15** — PythonModel hashes to hex `8926c6d…`, queries Lakebase for 5 candidate trucks, filters to 3 feasible, evaluates 12 insertion permutations, picks Truck 3 at index 2 (Δ = 3.2 min).
5. **t=1.20** — App receives the response and executes the conditional `UPDATE` against `truck_routes`.
6. **t=1.21** — UI's next poll cycle pulls the new `route_array`; Deck.gl redraws the path. The dropped pin turns from red to green.
7. **t=2.5** — Simulator's next tick reads the new route, recomputes its vector, and the truck visibly turns toward the pickup.

---

## What This Architecture Proves

- **Databricks Apps** as an interactive operational surface, not a dashboard.
- **Model Serving** hosting non-trivial Python logic (OR solver + state hydration) with sub-second latency.
- **Lakebase** bridging analytical storage and OLTP, serving both reads and writes from the same surface that the streaming pipeline writes to.
- **ZeroBus + SDP** handling unbounded telemetry without a message broker.
- **Unity Catalog** governing all of it — tables, model, app, and Lakebase under one permission model.

## What It Doesn't Claim

- Not Spark Real-Time Mode. ZeroBus writes to Delta, so the telemetry sync is standard micro-batch (~2–5s). The interactive path is fast because it bypasses streaming entirely.
- Not Online Tables / Feature Serving. This is plain Lakebase Postgres — **not** the Databricks Feature Store. The Online Feature Store is populated by a one-directional managed sync from an offline Delta table and is read-only at serving time, which is incompatible with the App's direct-write requirement. The solver reads the latest state by querying these Lakebase tables directly via `psycopg2` at `predict()` time; the App writes to them directly. Dual-purposing one store this way keeps reads and writes on the same committed source of truth.
- Not a global VRP re-solver. The OR logic is a local insertion heuristic — additive only, never reshuffles committed stops.

## Scale-Out Story (If Asked)

If row-lock contention on `truck_routes` becomes a real concern (high-density urban surges), evolve the write path to event sourcing: App pushes `RouteUpdateEvent` to a Kafka/Kinesis stream, a single Spark Streaming consumer serializes writes to Lakebase, conflicts get auto-routed back through Model Serving. No code change to the App or solver — only the write sink swaps.
