"""Run the SQL files of the Gold layer: sql/gold/ and sql/public/, one file per table (CMP-05, CMP-07).

A file is one SELECT. It reads temporary views, and it gets every limit, date and identifier as a named parameter,
so that no setting is written in SQL (build specification §4.4).
"""

from collections.abc import Iterable

from pyspark.sql import DataFrame

from crp.common.context import Context
from crp.common.settings import REPOSITORY

SQL_FOLDER = REPOSITORY / "sql"


def select_from_file(ctx: Context, name: str) -> DataFrame:
    """Return the result of one file, for example gold/dim_state."""
    text = (SQL_FOLDER / f"{name}.sql").read_text(encoding="utf-8")
    return ctx.spark.sql(text, args=parameters(ctx))


def parameters(ctx: Context) -> dict[str, object]:
    """Return the values that the files can use, for example :low_observations."""
    settings = ctx.settings
    return {
        "run_id": ctx.run_id,
        "release": settings.release,
        "data_cut_off": settings.data_cut_off,
        "low_observations": settings.limits.low_observations,
        "ltv_limit": settings.segments.ltv_limit,
        "fico_middle": settings.segments.fico_middle,
        "fico_high": settings.segments.fico_high,
        "covid_start": settings.periods.covid_start,
        "covid_end": settings.periods.covid_end,
        "assistance_plan_start": settings.periods.assistance_plan_start,
    }


def make_views(ctx: Context, tables: Iterable[str], vintages: Iterable[int] | None = None) -> None:
    """Make a view for each table. Silver tables keep their layer in the name: silver_loan_performance.

    With `vintages`, the views hold only these vintages.
    """
    for table in tables:
        ctx.tables.read(table, vintages).createOrReplaceTempView(view_name(table))


def view_name(table: str) -> str:
    layer, _, name = table.partition(".")
    return name if layer == "gold" else f"{layer}_{name}"
