"""build-measures: the seven tables that the report shows, for all vintages in Gold (CMP-05)."""

from pyspark.sql import functions as F

from crp.checks.records import RUN_INPUT, SOURCE_MANIFEST, add_records
from crp.common.context import Context, TaskResult
from crp.gold.grains import DIMENSIONS, ECONOMY, LOAN_FACTS, MEASURES
from crp.gold.sql_files import make_views, select_from_file
from crp.silver.build_silver import ORIGINATION, PERFORMANCE
from crp.silver.economic_tables import MORTGAGE_RATE, UNEMPLOYMENT


def run(ctx: Context) -> TaskResult:
    """Record the source files behind the measures, then replace every measure."""
    record_inputs(ctx)
    make_views(ctx, [f"gold.{name}" for name in (*DIMENSIONS, *LOAN_FACTS, *ECONOMY)])
    for name in MEASURES:
        ctx.tables.replace(f"gold.{name}", select_from_file(ctx, f"gold/{name}"))
    return TaskResult(
        rows_in=ctx.tables.read("gold.fact_loan_month").count(),
        rows_out=sum(ctx.tables.read(f"gold.{name}").count() for name in MEASURES),
    )


def record_inputs(ctx: Context) -> None:
    """Name every source file behind the measures of this run, with its checksum and the run that loaded it (R3).

    A run can select one vintage, but the measures cover all vintages in Gold. Rows of Silver keep the run that loaded
    them, so files of earlier runs are found too.
    """
    loans = ctx.tables.read("gold.dim_loan").select("vintage").distinct()
    vintages = [row["vintage"] for row in loans.collect()]
    files = None
    for table in (ORIGINATION, PERFORMANCE, UNEMPLOYMENT, MORTGAGE_RATE):
        is_loan_table = table in (ORIGINATION, PERFORMANCE)
        vintage = F.col("vintage") if is_loan_table else F.lit(None).cast("int")
        rows = ctx.tables.read(table, vintages if is_loan_table else None)
        counted = rows.groupBy(vintage.alias("vintage"), "source_file", F.col("run_id").alias("loaded_by_run_id"))
        counted = counted.agg(F.count("*").alias("rows"))
        files = counted if files is None else files.unionByName(counted)
    manifest = ctx.tables.read(SOURCE_MANIFEST).select(
        F.col("run_id").alias("loaded_by_run_id"), "source_file", "file_type", "checksum"
    )
    known = files.join(manifest.distinct(), ["loaded_by_run_id", "source_file"], "left")
    add_records(ctx, RUN_INPUT, [row.asDict() for row in known.orderBy("vintage", "source_file").collect()])
