"""load-bronze: read all waiting messages and store the new lines (CMP-03, TR-03)."""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from crp.bronze.loan_tables import COLUMNS, LOAN_TABLES, read_loan_lines
from crp.checks.bronze import BRONZE_CHECKS
from crp.checks.check import run_checks
from crp.common.context import Context, TaskResult
from crp.common.layout import KINDS
from crp.common.message import MESSAGE_SCHEMA, topic_name
from crp.producer.channels import messages_folder


def run(ctx: Context) -> TaskResult:
    """Load both topics, then compare every file with the manifest."""
    for kind in KINDS:
        ctx.tables.create(LOAN_TABLES[kind], COLUMNS, partition_by="vintage")
        _load_topic(ctx, kind)
    run_checks(ctx, "bronze", BRONZE_CHECKS)
    rows = sum(read_loan_lines(ctx, kind).count() for kind in KINDS)
    return TaskResult(rows_out=rows)


def _load_topic(ctx: Context, kind: str) -> None:
    """Read everything that waits, remember the position, and stop ("available now")."""
    target = ctx.tables.path(LOAN_TABLES[kind])

    def store(batch: DataFrame, _: int) -> None:
        store_new_lines(batch, target)

    # The position is kept on a local disk: Spark needs an atomic rename there, which S3 storage does not have.
    checkpoint = ctx.settings.folders.work / "checkpoints" / topic_name(ctx.settings.kafka, kind)
    query = (
        _waiting_messages(ctx, kind)
        .writeStream.foreachBatch(store)
        .option("checkpointLocation", f"file://{checkpoint}")
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()


def _waiting_messages(ctx: Context, kind: str) -> DataFrame:
    """Return the message texts as a stream with one column, value."""
    if ctx.source == "files":
        folder = messages_folder(ctx, kind)
        folder.mkdir(parents=True, exist_ok=True)
        return ctx.spark.readStream.text(f"file://{folder}")
    kafka = ctx.settings.kafka
    return (
        ctx.spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", kafka.bootstrap_servers)
        .option("subscribe", topic_name(kafka, kind))
        .option("startingOffsets", "earliest")
        .load()
        .select(F.col("value").cast("string"))
    )


def store_new_lines(batch: DataFrame, target: str) -> None:
    """Insert the lines whose key is not in the table yet.

    The same key can be twice in one batch, because a file may be sent twice before it is loaded. An insert-only
    merge would store both, so the copies are removed first.
    """
    lines = (
        batch.select(F.from_json("value", MESSAGE_SCHEMA).alias("m"))
        .select(
            F.col("m.key").alias("record_key"),
            *(f"m.{name}" for name in ("raw_line", "source_file", "line_no", "release", "vintage", "run_id")),
            F.current_timestamp().alias("loaded_at"),
        )
        .dropDuplicates(["record_key"])
    )
    lines.createOrReplaceTempView("new_lines")
    batch.sparkSession.sql(f"""
        MERGE INTO delta.`{target}` AS stored
        USING new_lines AS new
        ON stored.vintage = new.vintage AND stored.record_key = new.record_key
        WHEN NOT MATCHED THEN INSERT *""")
