"""What must be true before a step may use the tables of an earlier one (Technical Design §6.6: "no blocking failure").

A complete run stops at its first failed check. These gates do the same for a step that somebody starts alone, and for
--mode measures-only, which uses tables that an earlier run has written.
"""

from collections.abc import Iterable

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from crp.checks.check import BLOCK
from crp.checks.records import DQ_RESULT, RECONCILIATION, add_records
from crp.common.context import Context
from crp.common.errors import CheckFailed

_SILVER_CHECKED = "silver_checked"


def require_complete_bronze(ctx: Context) -> None:
    """Before build-silver: every line of the selected vintages is in Bronze."""
    missing = sorted(set(ctx.vintages) - reconciled_vintages(ctx))
    if missing:
        raise CheckFailed(f"Bronze is not complete for {_names(missing)}. The checks of load-bronze must pass first")


def reconciled_vintages(ctx: Context) -> set[int]:
    """Return the vintages whose latest load has all lines of the files and the expected number of loans (AC-11)."""
    good = set(ctx.settings.vintages)
    # Conditions as text: F.col needs a running Spark, and as a single step this is the first thing that happens.
    sources = {
        RECONCILIATION: ("control = 'CTL-01'", ("vintage", "name", "item")),
        DQ_RESULT: ("name = 'dq_loan_count'", ("vintage",)),
    }
    for table, (condition, key) in sources.items():
        if not ctx.tables.exists(table):
            return set()
        latest = _latest(ctx.tables.read(table).where(condition), *key)
        vintages = latest.groupBy("vintage").agg(F.every("passed").alias("passed")).where("passed").collect()
        good &= {row["vintage"] for row in vintages}
    return good


def mark_silver(ctx: Context, passed: bool) -> None:
    """Remember whether the rows that Silver now has for the selected vintages have passed check-silver.

    build-silver calls this before its first change, so an interrupted build counts as not checked.
    """
    detail = "passed check-silver" if passed else "written again, check-silver has not passed yet"
    facts = {"layer": "silver", "kind": "gate", "name": _SILVER_CHECKED, "rule": "CMP-06", "severity": BLOCK}
    rows = [facts | {"vintage": vintage, "passed": passed, "detail": detail} for vintage in ctx.vintages]
    add_records(ctx, DQ_RESULT, rows)


def require_checked_silver(ctx: Context, vintages: Iterable[int]) -> None:
    """Before build-dimensions: every vintage that goes to Gold has passed check-silver since it was last written."""
    marks = ctx.tables.read(DQ_RESULT).where(F.col("name") == _SILVER_CHECKED)
    good = {row["vintage"] for row in _latest(marks, "vintage").where("passed").collect()}
    missing = sorted(set(vintages) - good)
    if missing:
        raise CheckFailed(f"Silver has not passed check-silver for {_names(missing)}. Run these vintages again first")


def require_checked_gold(ctx: Context, run_id: str) -> None:
    """Before the export: check-gold has seen the measures of this run, and no blocking check of the run has failed."""
    results = critical_checks(ctx, run_id).select("layer", "name", "passed").collect()
    failed = sorted({row["name"] for row in results if not row["passed"]})
    if failed:
        raise CheckFailed(f"Nothing is exported: run {run_id} has failed blocking checks: {', '.join(failed)}")
    if "gold" not in {row["layer"] for row in results}:
        raise CheckFailed(f"Nothing is exported: check-gold has not checked the measures of run {run_id}")


def critical_checks(ctx: Context, run_id: str) -> DataFrame:
    """Return the blocking checks of a run. The latest result counts when a step was repeated."""
    results = ctx.tables.read(DQ_RESULT).where((F.col("run_id") == run_id) & (F.col("kind") == "check"))
    return _latest(results.where(F.col("severity") == BLOCK), "layer", "name", "rule", "table_name", "vintage")


def _latest(results: DataFrame, *key: str) -> DataFrame:
    return results.groupBy(*key).agg(F.max_by("passed", "recorded_at").alias("passed"))


def _names(vintages: Iterable[int]) -> str:
    return ", ".join(map(str, vintages))
