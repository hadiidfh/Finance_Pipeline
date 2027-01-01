"""silver.loan_performance: one clean row per loan and month, with the tags of the data quality rules."""

from decimal import Decimal

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from crp.common.layout import load_layout
from crp.common.settings import Settings
from crp.silver.companies import company_group
from crp.silver.origination import not_in_list
from crp.silver.parse import ORIGIN, checked_rate, months_from, without_codes
from crp.silver.rules import error_tags, find_rule, max_severity

KIND = "performance"
# The published loss is the sum of the first list. Total expenses are the sum of the second one (CRS-06).
_LOSS_PARTS = "removal_upb net_sales_proceeds accrued_interest total_expenses mi_recoveries non_mi_recoveries"
_EXPENSE_PARTS = "legal_costs maintenance_costs taxes_insurance misc_expenses"
# Derived columns, each behind the source column that it explains.
_DERIVED = {
    "current_upb": ["upb_is_rounded"],
    "status_code": ["months_delinquent"],
    "source_loan_age": ["loan_age_calc"],
    "current_rate": ["current_rate_raw", "current_rate_missing_reason"],
    "actual_loss": ["loss_missing_reason"],
    "eltv": ["eltv_missing_reason"],
    "assistance_plan": ["plan_available"],
    "servicer_name": ["servicer_group"],
}


def clean_performance(rows: DataFrame, loans: DataFrame, settings: Settings) -> DataFrame:
    """Return the Silver table for rows that passed the quarantine. `loans` is silver.loan_origination."""
    first_payments = loans.select("vintage", "loan_id", "first_payment_month")
    rows = without_codes(rows, KIND).join(F.broadcast(first_payments), ["vintage", "loan_id"])
    rows = _with_derived_columns(rows, settings)
    tagged = rows.withColumn("error_tags", error_tags(KIND, conditions(settings))).withColumn(
        "max_severity", max_severity(KIND)
    )
    names = [
        name for column in load_layout()[KIND] for name in (column.silver_name, *_DERIVED.get(column.silver_name, []))
    ]
    return tagged.select(*names, "error_tags", "max_severity", *ORIGIN)


def _with_derived_columns(rows: DataFrame, settings: Settings) -> DataFrame:
    rounded_up_to = find_rule("UPB_PARTS_MISMATCH").limit["rounded_up_to_age"]
    rows = rows.withColumns(
        {
            **checked_rate("current_rate", find_rule("RATE_INVALID").limit["highest"]),
            # RA and XX are not a number of months, so they stay null (T-05).
            "months_delinquent": F.when(F.col("status_code").rlike(r"^\d{2}$"), F.col("status_code").try_cast("int")),
            # The published age starts again after a modification. This one does not (T-06, TR-04).
            "loan_age_calc": months_from("first_payment_month", "report_month") + 1,
            "plan_available": F.col("report_month") >= F.lit(settings.periods.assistance_plan_start),
            "upb_is_rounded": F.coalesce(F.col("source_loan_age") <= rounded_up_to, F.lit(False)),
            "servicer_group": company_group("servicer_name"),
            "loss_missing_reason": _loss_missing_reason(settings),
        }
    )
    history = Window.partitionBy("vintage", "loan_id").orderBy("report_month")
    until_now = history.rowsBetween(Window.unboundedPreceding, Window.currentRow)
    earlier = history.rowsBetween(Window.unboundedPreceding, -1)
    modified = F.col("modification_flag").isNotNull()
    rows = rows.withColumn("age_restarted", modified & (F.col("source_loan_age") < F.col("loan_age_calc")))
    return rows.withColumns(
        {
            "previous_month": F.lag("report_month").over(history),
            "previous_delinquent": F.lag("months_delinquent").over(history),
            "exits_before": F.count("exit_code").over(earlier),
            "restarts": F.count_if("age_restarted").over(until_now),
        }
    )


def _loss_missing_reason(settings: Settings) -> Column:
    """Say why a loan that ended with a possible loss has no loss value. The value itself stays empty (T-07)."""
    last_months = find_rule("LOSS_MISSING_EXPLAINED").limit["last_months"]
    cut_off_month = F.trunc(F.lit(settings.data_cut_off), "month")
    exit_month = F.coalesce("exit_date", "report_month")
    near_cut_off = exit_month.between(F.add_months(cut_off_month, 1 - last_months), cut_off_month)
    reason = (
        F.when(F.col("defect_settlement_date").isNotNull(), F.lit("defect_settled"))
        .when(near_cut_off, F.lit("near_cutoff"))
        .otherwise(F.lit("unexplained"))
    )
    return F.when(F.col("exit_code").isin(_loss_codes()) & F.col("actual_loss").isNull(), reason)


def _loss_codes() -> list[str]:
    return find_rule("LOSS_WRONG_CODE").limit["loss_codes"]


def conditions(settings: Settings) -> dict[str, Column]:
    """Return one condition per tag. The limits come from config/dq_rules.yaml and the settings."""
    col = F.col
    exit_code, loss, upb = col("exit_code"), col("actual_loss"), col("current_upb")
    upb_limit = {name: Decimal(str(value)) for name, value in find_rule("UPB_PARTS_MISMATCH").limit.items()}
    upb_tolerance = F.when(col("upb_is_rounded"), upb_limit["rounded_tolerance"]).otherwise(upb_limit["tolerance"])
    upb_difference = F.abs(upb - col("interest_bearing_upb") - col("non_interest_upb"))
    loss_difference = F.greatest(F.abs(_sum(_LOSS_PARTS) - loss), F.abs(_sum(_EXPENSE_PARTS) - _sum("total_expenses")))
    next_month = F.add_months("previous_month", 1)
    exit_months_apart = F.abs(F.months_between("exit_date", "report_month"))
    return {
        "RATE_INVALID": col("current_rate_missing_reason") == "out_of_range",
        "UPB_NEGATIVE": upb < 0,
        "UPB_ZERO_ACTIVE": (upb == 0) & exit_code.isNull(),
        "STATUS_NOT_LISTED": ~F.coalesce(col("status_code").rlike(r"^(\d{2}|RA|XX)$"), F.lit(False)),
        "LOSS_SIGN_UNUSUAL": (F.greatest("net_sales_proceeds", "mi_recoveries", "non_mi_recoveries") > 0)
        | (col("total_expenses") < 0),
        "EXIT_CODE_NOT_LISTED": ~exit_code.isin(find_rule("EXIT_CODE_NOT_LISTED").limit),
        "CATEGORY_MISMATCH": not_in_list(find_rule("CATEGORY_MISMATCH").limit[KIND]),
        "PLAN_BEFORE_2014": col("assistance_plan").isNotNull() & ~col("plan_available"),
        "UPB_PARTS_MISMATCH": upb_difference > upb_tolerance,
        "LOSS_WRONG_CODE": loss.isNotNull() & ~F.coalesce(exit_code.isin(_loss_codes()), F.lit(False)),
        "LOSS_MISSING_EXPLAINED": col("loss_missing_reason") != "unexplained",
        "LOSS_MISSING_UNEXPLAINED": col("loss_missing_reason") == "unexplained",
        "LOSS_PARTS_MISMATCH": loss.isNotNull() & (loss_difference > settings.limits.loss_parts_tolerance),
        "EXIT_DATE_DIFF": exit_months_apart > find_rule("EXIT_DATE_DIFF").limit["months"],
        "STATUS_JUMP": (col("report_month") == next_month)
        & (col("months_delinquent") > col("previous_delinquent") + 1),
        "ROW_AFTER_EXIT": col("exits_before") > 0,
        "MONTH_GAP": col("report_month") > next_month,
        "LATE_ENTRY": col("previous_month").isNull()
        & (col("loan_age_calc") - 1 > find_rule("LATE_ENTRY").limit["months"]),
        "SOURCE_AGE_RESTARTED": col("age_restarted") & (col("restarts") == 1),
    }


def _sum(names: str) -> Column:
    """Add amounts. An empty part of a loss counts as 0, because only the parts that exist are published."""
    total = F.lit(0).cast("decimal(14,2)")
    for name in names.split():
        total = total + F.coalesce(F.col(name), F.lit(0).cast("decimal(14,2)"))
    return total
