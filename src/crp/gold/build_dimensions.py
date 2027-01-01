"""build-dimensions: the tables that give loans, months, states and codes their names and groups (CMP-05)."""

from pyspark.sql import DataFrame

from crp.checks.gates import require_checked_silver
from crp.common.context import Context, TaskResult
from crp.common.settings import CONFIG_FOLDER, read_yaml
from crp.gold.grains import DIMENSIONS
from crp.gold.sql_files import make_views, select_from_file
from crp.silver.build_silver import ORIGINATION, PERFORMANCE
from crp.silver.economic_tables import MORTGAGE_RATE, UNEMPLOYMENT


def run(ctx: Context) -> TaskResult:
    """Replace every dimension. They cover the vintages of this run and those that are in Gold already."""
    vintages = _vintages(ctx)
    require_checked_silver(ctx, vintages)
    make_views(ctx, (ORIGINATION, PERFORMANCE), vintages)
    make_views(ctx, (UNEMPLOYMENT, MORTGAGE_RATE))
    _listed_states(ctx).createOrReplaceTempView("listed_states")
    for name in DIMENSIONS:
        ctx.tables.replace(f"gold.{name}", select_from_file(ctx, f"gold/{name}"))
    return TaskResult(
        rows_in=ctx.tables.read(ORIGINATION, vintages).count(), rows_out=ctx.tables.read("gold.dim_loan").count()
    )


def _vintages(ctx: Context) -> list[int]:
    """Leave out a vintage that is only in Silver: its run stopped there, so no measure may show it with 0 loans."""
    vintages = set(ctx.vintages)
    if ctx.tables.exists("gold.fact_loan_month"):
        rows = ctx.tables.read("gold.fact_loan_month").select("vintage").distinct().collect()
        vintages |= {row["vintage"] for row in rows}
    return sorted(vintages)


def _listed_states(ctx: Context) -> DataFrame:
    states = read_yaml(CONFIG_FOLDER / "state_fips.yaml")
    rows = [(entry["state"], entry["name"], entry["unemployment_series"]) for entry in states]
    return ctx.spark.createDataFrame(rows, "state_key string, state_name string, has_unemployment_series boolean")
