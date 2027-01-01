"""Checks of the Bronze layer: nothing is lost between the file and the table (CTL-01, AC-11)."""

from pyspark.sql import functions as F

from crp.bronze.loan_tables import LOAN_TABLES, raw_field, read_loan_lines
from crp.checks.check import BLOCK, Check
from crp.checks.reconcile import Comparison, compare
from crp.checks.records import SOURCE_MANIFEST
from crp.common.context import Context
from crp.common.layout import KINDS


def file_completeness(ctx: Context) -> list[Check]:
    """Lines in the file = messages sent = rows in Bronze, for every file of this run (CTL-01)."""
    # A step that is repeated in the same run sends the same months again, so each month counts once.
    month = ["file_type", "vintage", "source_file", "report_month", "status"]
    manifest = ctx.tables.read(SOURCE_MANIFEST).where(F.col("run_id") == ctx.run_id).dropDuplicates(month)
    files = {
        (row["file_type"], row["vintage"]): row
        for row in manifest.groupBy("file_type", "vintage", "source_file")
        .agg(
            F.max(F.when(F.col("status") == "sending", F.col("lines"))).alias("lines"),
            F.sum(F.when(F.col("status") == "sent", F.col("messages_sent"))).alias("messages"),
        )
        .collect()
    }
    comparisons = []
    for kind in KINDS:
        stored = dict(read_loan_lines(ctx, kind).groupBy("vintage").count().collect())
        for vintage in ctx.vintages:
            file = files.get((kind, vintage))
            name = file["source_file"] if file else f"{kind} {vintage}"
            lines, messages = (file["lines"], file["messages"]) if file else (None, None)
            rows = stored.get(vintage, 0)
            comparisons += [
                Comparison("CTL-01", "lines and messages", vintage, name, "lines", lines, "messages", messages),
                Comparison("CTL-01", "messages and Bronze", vintage, name, "messages", messages, "rows", rows),
            ]
    return [compare(ctx, "file_completeness", "CTL-01, FR-01", comparisons)]


def dq_loan_count(ctx: Context) -> list[Check]:
    """Every vintage has the expected number of distinct loans (SCH-07)."""
    loan_id = raw_field("origination", "loan_id")
    counts = dict(
        read_loan_lines(ctx, "origination").groupBy("vintage").agg(F.count_distinct(loan_id).alias("loans")).collect()
    )
    results = []
    for vintage in ctx.vintages:
        found, expected = counts.get(vintage, 0), ctx.settings.expected_loans[vintage]
        detail = f"{found} distinct loans, expected {expected}"
        table = LOAN_TABLES["origination"]
        passed = found == expected
        results.append(Check("dq_loan_count", "SCH-07, AC-11", BLOCK, passed, detail, table, vintage, checked=found))
    return results


BRONZE_CHECKS = (file_completeness, dq_loan_count)
