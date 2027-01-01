"""build-silver: typed, cleaned and tagged tables, and the quarantine (CMP-04)."""

from pyspark.sql import DataFrame

from crp.bronze.loan_tables import read_loan_lines
from crp.checks.gates import mark_silver, require_complete_bronze
from crp.common.context import Context, TaskResult
from crp.common.layout import KINDS
from crp.silver.economic_tables import MORTGAGE_RATE, UNEMPLOYMENT, mortgage_rate_week, state_unemployment
from crp.silver.origination import clean_origination
from crp.silver.parse import typed_lines
from crp.silver.performance import clean_performance
from crp.silver.quarantine import QUARANTINE, find_problems, quarantine_rows, usable_rows

ORIGINATION, PERFORMANCE = "silver.loan_origination", "silver.loan_performance"
LOAN_TABLES = {"origination": ORIGINATION, "performance": PERFORMANCE}


def run(ctx: Context) -> TaskResult:
    """Replace the selected vintages. Origination comes first, because performance rows need a clean loan."""
    require_complete_bronze(ctx)
    mark_silver(ctx, passed=False)
    # The economic tables are small and serve all vintages, so they are replaced as a whole.
    ctx.tables.replace(UNEMPLOYMENT, state_unemployment(ctx))
    ctx.tables.replace(MORTGAGE_RATE, mortgage_rate_week(ctx))

    loans = find_problems(_typed(ctx, "origination"), "origination")
    ctx.tables.replace_vintages(ORIGINATION, clean_origination(usable_rows(loans)), ctx.vintages)
    clean_loans = ctx.tables.read(ORIGINATION, ctx.vintages)
    months = find_problems(_typed(ctx, "performance"), "performance", clean_loans)
    clean_months = clean_performance(usable_rows(months), clean_loans, ctx.settings)
    ctx.tables.replace_vintages(PERFORMANCE, clean_months, ctx.vintages)
    rejected = quarantine_rows(loans).unionByName(quarantine_rows(months))
    ctx.tables.replace_vintages(QUARANTINE, rejected, ctx.vintages)
    return TaskResult(
        rows_in=sum(read_loan_lines(ctx, kind).count() for kind in KINDS),
        rows_out=sum(ctx.tables.read(table, ctx.vintages).count() for table in LOAN_TABLES.values()),
    )


def _typed(ctx: Context, kind: str) -> DataFrame:
    return typed_lines(read_loan_lines(ctx, kind), kind)
