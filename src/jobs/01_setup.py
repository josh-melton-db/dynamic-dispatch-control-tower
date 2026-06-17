# Databricks notebook source
# MAGIC %md
# MAGIC # 01 — Create UC schema and Delta bronze tables

# COMMAND ----------

spark.sql("SELECT 1")

dbutils.widgets.text("catalog", "demos")
dbutils.widgets.text("schema", "dynamic_dispatch")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")

ddl = f"""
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
for stmt in ddl.strip().split(";\n\n"):
    if stmt.strip():
        spark.sql(stmt)

print(f"UC schema and bronze tables ready: {catalog}.{schema}")
