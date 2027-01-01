"""The numbers of tools/control_totals.py, taken from the stored tables (check 10).

    python -m crp.verify.stored_totals ENV SOURCE ANSWER.json

The control tool counts text in the raw file. This module counts what the pipeline stored, and gives the numbers the
same names, so that they can be compared one by one. It uses Spark, because the real tables are large. A process of its
own gives the memory back at the end.
"""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

from pyspark.sql import Column, DataFrame, Row, Window
from pyspark.sql import functions as F

from crp.common.context import Context
from crp.common.errors import PipelineError
from crp.common.masking import mask
from crp.common.settings import REPOSITORY, load_settings

PLACEHOLDERS = (
    "fico mi_pct cltv dti ltv units property_type num_borrowers first_time_homebuyer occupancy channel "
    "loan_purpose postal_code"
).split()


def read_totals(env: str, source: str, variables: Mapping[str, str], answer: Path) -> dict[int, dict]:
    """Return the totals of every vintage. `variables` are the environment variables that lead to the tables."""
    done = subprocess.run(
        [sys.executable, "-m", "crp.verify.stored_totals", env, source, str(answer)],
        env=os.environ | {"PYTHONPATH": str(REPOSITORY / "src")} | variables,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    if done.returncode:
        last = [line for line in done.stderr.splitlines() if line.strip()][-1:]
        raise PipelineError(f"The stored tables could not be counted. {mask(' '.join(last))}")
    return {int(vintage): totals for vintage, totals in json.loads(answer.read_text(encoding="utf-8")).items()}


def main(env: str, source: str, answer: str) -> int:
    settings = load_settings(env)
    ctx = Context(settings, "verify-read", settings.vintages, source)
    totals = {vintage: stored_totals(ctx, vintage) for vintage in settings.vintages}
    Path(answer).write_text(json.dumps(totals), encoding="utf-8")
    return 0


def stored_totals(ctx: Context, vintage: int) -> dict[str, dict[str, object]]:
    def table(name: str) -> DataFrame:
        return ctx.tables.read(name).where(F.col("vintage") == vintage)

    return {
        "origination": _origination(table("silver.loan_origination")),
        "performance": _performance(table("silver.loan_performance"))
        | {
            "loans_by_exit_code": _loans_by_exit_code(table("gold.fact_exit")),
            "loans_meeting_brl_01": table("gold.fact_default").count(),
        },
    }


def _origination(loans: DataFrame) -> dict[str, object]:
    def not_available(column: str) -> Column:
        return F.count_if(F.col(f"{column}_missing_reason") == "not_available")

    row = loans.agg(
        F.count("*").alias("lines"),
        F.count_distinct("loan_id").alias("distinct_loans"),
        F.count_if(F.col("orig_rate_missing_reason") == "out_of_range").alias("rate_invalid"),
        F.count_if(F.col("dti_missing_reason") == "not_applicable_harp").alias("dti_999_harp_y"),
        *(not_available(column).alias(f"code_{column}") for column in PLACEHOLDERS),
    ).first()
    codes = {column: row[f"code_{column}"] for column in PLACEHOLDERS}
    other_dti = codes["dti"]
    # The control tool counts the code 999 itself, whatever its reason is.
    codes["dti"] += row["dti_999_harp_y"]
    names = ("lines", "distinct_loans", "rate_invalid", "dti_999_harp_y")
    return {name: row[name] for name in names} | {"placeholders": codes, "dti_999_not_harp_y": other_dti}


def _performance(rows: DataFrame) -> dict[str, object]:
    def tagged(tag: str) -> Column:
        return F.count_if(F.array_contains("error_tags", tag))

    order = Window.partitionBy("loan_id").orderBy("report_month")
    both_numbers = F.col("months_delinquent").isNotNull() & F.lag("months_delinquent").over(order).isNotNull()
    next_month = F.add_months(F.lag("report_month").over(order), 1) == F.col("report_month")
    row = (
        rows.withColumn("is_step", both_numbers & next_month)
        .agg(
            F.count("*").alias("lines"),
            F.count_distinct("loan_id").alias("distinct_loans"),
            F.date_format(F.min("report_month"), "yyyyMM").alias("first_report_month"),
            F.date_format(F.max("report_month"), "yyyyMM").alias("last_report_month"),
            F.count("actual_loss").alias("actual_loss_rows"),
            F.count_if("is_step").alias("status_steps_compared"),
            tagged("STATUS_JUMP").alias("status_jump"),
            tagged("MONTH_GAP").alias("month_gap"),
            tagged("UPB_ZERO_ACTIVE").alias("upb_zero_active"),
            tagged("RATE_INVALID").alias("rate_invalid"),
            F.count_if(F.col("assistance_plan") == "F").alias("plan_f_rows"),
            F.count_if(F.col("eltv_missing_reason") == "not_available").alias("eltv_999"),
            F.count_if(F.col("status_code") == "XX").alias("status_xx_rows"),
            F.count_if(F.col("status_code") == "RA").alias("status_ra_rows"),
            tagged("STATUS_NOT_LISTED").alias("status_not_listed_rows"),
            (F.count("*") - F.count_distinct("loan_id", "report_month")).alias("duplicate_loan_month_rows"),
        )
        .first()
    )
    return row.asDict() | {"actual_loss_by_exit_code": _loss_by_exit_code(rows)}


def _loss_by_exit_code(rows: DataFrame) -> dict[str, str]:
    totals = rows.where("actual_loss IS NOT NULL").groupBy(_code("exit_code")).agg(F.sum("actual_loss")).collect()
    return {code: f"{Decimal(total):.2f}" for code, total in totals}


def _loans_by_exit_code(loans: DataFrame) -> dict[str, int]:
    counts: list[Row] = loans.groupBy(_code("exit_code")).count().collect()
    return dict(map(tuple, counts))


def _code(column: str) -> Column:
    """The control tool writes "none" for a loan or a row without an exit code."""
    return (
        F.when(F.col(column).isNull() | (F.col(column) == "not ended"), "none").otherwise(F.col(column)).alias("code")
    )


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
