"""Lakebase DDL and seed SQL for the dispatch demo."""

LAKEBASE_DDL = """
CREATE TABLE IF NOT EXISTS public.truck_locations (
    truck_id           INT PRIMARY KEY,
    lat                DOUBLE PRECISION NOT NULL,
    lon                DOUBLE PRECISION NOT NULL,
    heading            DOUBLE PRECISION,
    speed_mph          DOUBLE PRECISION,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.truck_state (
    truck_id           INT PRIMARY KEY,
    current_hex        TEXT NOT NULL,
    total_capacity     INT NOT NULL DEFAULT 12,
    remaining_capacity INT NOT NULL,
    shift_ends_at      TIMESTAMPTZ NOT NULL,
    status             TEXT NOT NULL DEFAULT 'active'
);
ALTER TABLE public.truck_state ADD COLUMN IF NOT EXISTS total_capacity INT NOT NULL DEFAULT 12;
CREATE INDEX IF NOT EXISTS idx_truck_state_hex ON public.truck_state(current_hex);

CREATE TABLE IF NOT EXISTS public.truck_routes (
    truck_id           INT PRIMARY KEY,
    route_array        JSONB NOT NULL DEFAULT '[]'::jsonb,
    version            INT NOT NULL DEFAULT 1,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.pickup_requests (
    pickup_id          TEXT PRIMARY KEY,
    lat                DOUBLE PRECISION NOT NULL,
    lon                DOUBLE PRECISION NOT NULL,
    size_units         INT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'pending',
    assigned_truck_id  INT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    assigned_at        TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.delivery_requests (
    delivery_id        TEXT PRIMARY KEY,
    lat                DOUBLE PRECISION NOT NULL,
    lon                DOUBLE PRECISION NOT NULL,
    size_units         INT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'pending',
    assigned_truck_id  INT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    assigned_at        TIMESTAMPTZ,
    completed_at       TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.routing_decisions (
    decision_id        BIGSERIAL PRIMARY KEY,
    pickup_id          TEXT NOT NULL,
    assigned_truck_id  INT,
    insertion_index    INT,
    route_array        JSONB,
    marginal_km        DOUBLE PRECISION,
    committed          BOOLEAN NOT NULL DEFAULT false,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

UC_DELTA_DDL = """
CREATE SCHEMA IF NOT EXISTS {catalog}.{schema};

CREATE TABLE IF NOT EXISTS {catalog}.{schema}.bronze_telemetry_events (
    event_id STRING,
    event_type STRING,
    truck_id INT,
    latitude DOUBLE,
    longitude DOUBLE,
    heading DOUBLE,
    speed_mph DOUBLE,
    pickup_id STRING,
    event_ts TIMESTAMP,
    ingested_at TIMESTAMP
) USING DELTA
CLUSTER BY (event_ts);

CREATE TABLE IF NOT EXISTS {catalog}.{schema}.bronze_routing_audit_events (
    event_id STRING,
    event_type STRING,
    pickup_id STRING,
    truck_id INT,
    route_array STRING,
    event_ts TIMESTAMP,
    ingested_at TIMESTAMP
) USING DELTA
CLUSTER BY (event_ts);
"""
