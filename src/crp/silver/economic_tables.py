"""The economic data in Silver: types and reasons for missing values, no business rule (T-16, T-17).

A text that is neither a number nor a mark for "missing" gives null without a reason. checks/economic.py blocks it.
"""

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from crp.bronze.bls_responses import state_series
from crp.bronze.load_economic import BLS_TABLE, FRED_TABLE
from crp.common.context import Context

UNEMPLOYMENT, MORTGAGE_RATE = "silver.state_unemployment", "silver.mortgage_rate_week"
NOT_PUBLISHED = "not_published"
YEARLY_AVERAGE = "M13"
_RATE = "decimal(6,3)"


def state_unemployment(ctx: Context) -> DataFrame:
    """One row per state and month of the latest response, in percent as published."""
    received = ctx.tables.read(BLS_TABLE)
    latest = received.agg(F.max("retrieved_at")).first()[0]
    states = ctx.spark.createDataFrame(list(state_series().items()), "series_id string, state_code string")
    is_month = F.col("period").rlike("^M(0[1-9]|1[0-2])$")
    month = F.when(is_month, F.concat("year", F.lit("-"), F.substring("period", 2, 2)))
    return (
        received.where((F.col("retrieved_at") == latest) & ~F.col("period").eqNullSafe(YEARLY_AVERAGE))
        .join(F.broadcast(states), "series_id", "left")
        .select(
            "state_code",
            _date(F.concat(month, F.lit("-01"))).alias("month"),
            *_rate("value", "unemployment_rate", ("", "-")),
            "series_id",
            "retrieved_at",
            "source_file",
            "run_id",
            "loaded_at",
        )
    )


def mortgage_rate_week(ctx: Context) -> DataFrame:
    """One row per week. Some weeks end on a Wednesday or Friday because of a holiday, so any weekday is right."""
    fields = F.split("raw_line", ",", -1)
    has_two_fields = F.size(fields) == 2
    weeks = ctx.tables.read(FRED_TABLE).select(
        F.when(has_two_fields, F.trim(F.get(fields, F.lit(0)))).alias("date_text"),
        # A line with another number of fields gets a text that is no number, so it is not taken for a missing value.
        F.when(has_two_fields, F.get(fields, F.lit(1))).otherwise(F.lit("wrong number of fields")).alias("rate_text"),
        "source_file",
        "line_no",
        "run_id",
        "loaded_at",
    )
    return weeks.select(
        _date(F.col("date_text")).alias("week_date"),
        # FRED marks a missing value with an empty field. Older files have a full stop.
        *_rate("rate_text", "mortgage_rate", ("", ".")),
        "source_file",
        "line_no",
        "run_id",
        "loaded_at",
    )


def _date(text: Column) -> Column:
    # A cast alone would also accept "2007" and make 1 January of it.
    return F.when(text.rlike(r"^\d{4}-\d{2}-\d{2}$"), text.try_cast("date"))


def _rate(source: str, name: str, missing_marks: tuple[str, ...]) -> tuple[Column, Column]:
    text = F.trim(F.coalesce(source, F.lit("")))
    is_missing = text.isin(*missing_marks)
    return (
        F.when(~is_missing, text.try_cast(_RATE)).alias(name),
        F.when(is_missing, F.lit(NOT_PUBLISHED)).alias("missing_reason"),
    )
