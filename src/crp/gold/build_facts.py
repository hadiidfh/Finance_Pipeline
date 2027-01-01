"""build-facts: loan-months, exits, losses and defaults of the selected vintages, and the economy (CMP-05)."""

from crp.common.context import Context, TaskResult
from crp.gold.grains import ECONOMY, LOAN_FACTS
from crp.gold.sql_files import make_views, select_from_file
from crp.silver.build_silver import PERFORMANCE
from crp.silver.economic_tables import MORTGAGE_RATE, UNEMPLOYMENT


def run(ctx: Context) -> TaskResult:
    """Replace the selected vintages of the loan facts, and the economy as a whole."""
    make_views(ctx, (PERFORMANCE, "gold.dim_loan"), ctx.vintages)
    for name in LOAN_FACTS:
        ctx.tables.replace_vintages(f"gold.{name}", select_from_file(ctx, f"gold/{name}"), ctx.vintages)
        make_views(ctx, (f"gold.{name}",), ctx.vintages)
    make_views(ctx, ("gold.dim_state", "gold.dim_month", UNEMPLOYMENT, MORTGAGE_RATE))
    for name in ECONOMY:
        ctx.tables.replace(f"gold.{name}", select_from_file(ctx, f"gold/{name}"))
    return TaskResult(
        rows_in=ctx.tables.read(PERFORMANCE, ctx.vintages).count(),
        rows_out=ctx.tables.read("gold.fact_loan_month", ctx.vintages).count(),
    )
