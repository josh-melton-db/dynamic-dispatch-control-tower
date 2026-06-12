"""Serverless Lakeflow pipeline: bronze telemetry -> silver + Lakebase upsert."""
from pyspark import pipelines as dp
from pyspark.sql import functions as F

catalog = spark.conf.get("dispatch.catalog")
schema = spark.conf.get("dispatch.schema")
bronze = f"{catalog}.{schema}.bronze_telemetry_events"
silver = f"{catalog}.{schema}.silver_telemetry_events"


@dp.table(name=silver, cluster_by=["event_ts"])
def silver_telemetry_events():
    return (
        spark.readStream.table(bronze)
        .filter(F.col("event_type").isin("gps_ping", "completion_event"))
        .withColumn(
            "current_hex",
            F.expr("h3_longlatash3(longitude, latitude, 8)"),
        )
        .withColumn("processed_at", F.current_timestamp())
    )


@dp.foreach_batch_sink(name="lakebase_state_sink")
def lakebase_state_sink(df, batch_id):
    from lakebase_writer import LakebaseTelemetryWriter

    writer = LakebaseTelemetryWriter()
    writer.write_batch(df, batch_id)


@dp.append_flow(target="lakebase_state_sink")
def telemetry_to_lakebase():
    return spark.readStream.table(silver)
