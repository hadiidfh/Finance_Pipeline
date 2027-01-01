"""Rows that cannot be used go to silver.quarantine with a reason (T-15, build specification §7.3).

A row that breaks several rules has one quarantine row per rule. Reasons name columns and counts, never a value.
"""

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from crp.common.layout import load_layout
from crp.silver.rules import find_rule

QUARANTINE = "silver.quarantine"
COLUMNS = ("record_key", "rule_id", "reason", "vintage", "source_file", "line_no", "raw_line", "run_id")


def find_problems(rows: DataFrame, kind: str, clean_loans: DataFrame | None = None) -> DataFrame:
    """Add the column `problems`: a list of (rule_id, reason), empty for a row that can be used.

    `clean_loans` has one row (vintage, loan_id) per loan of silver.loan_origination. It is needed for performance rows.
    """
    key = ["loan_id"] if kind == "origination" else ["loan_id", "report_month"]
    expected_fields = len(load_layout()[kind])
    has_layout = F.col("field_count") == expected_fields
    # A key column with an unreadable text is not missing. It is a failed conversion.
    missing = F.array_compact(
        F.array(*(F.when(F.col(name).isNull() & ~F.array_contains("invalid_dates", name), F.lit(name)) for name in key))
    )
    has_key = F.size(missing) == 0
    converted = (F.size("invalid_numbers") == 0) & (F.size("invalid_dates") == 0)
    usable = has_layout & has_key & converted

    same_key = Window.partitionBy("vintage", *key)
    copies = F.count_if("usable").over(same_key)
    usable_line = F.when(F.col("usable"), F.xxhash64("raw_line"))
    identical = F.min(usable_line).over(same_key) == F.max(usable_line).over(same_key)
    is_first = F.min(F.when(F.col("usable"), F.col("line_no"))).over(same_key) == F.col("line_no")
    rows = rows.withColumn("usable", usable).withColumns(
        {"copies": copies, "identical": identical, "is_first": is_first}
    )
    duplicate = F.col("usable") & (F.col("copies") > 1) & ~(F.col("identical") & F.col("is_first"))
    duplicate_tag = "DUPLICATE_LOAN" if kind == "origination" else "DUPLICATE_LOAN_MONTH"
    kind_of_copy = F.when(F.col("identical"), F.lit("identical, the first is kept")).otherwise(F.lit("not identical"))

    problems = [
        _problem(
            "LAYOUT_MISMATCH",
            ~has_layout,
            F.format_string(f"%d fields instead of {expected_fields}", "field_count"),
        ),
        _problem("MISSING_KEY", has_layout & ~has_key, F.array_join(missing, ", ")),
        _conversion_problem(has_layout & has_key & ~converted),
        _problem(duplicate_tag, duplicate, F.format_string("%d lines with this key, %s", "copies", kind_of_copy)),
    ]
    if clean_loans is not None:
        known = clean_loans.select("vintage", "loan_id", F.lit(True).alias("is_known"))
        rows = rows.join(F.broadcast(known), ["vintage", "loan_id"], "left")
        orphan = has_layout & F.col("loan_id").isNotNull() & F.col("is_known").isNull()
        problems.append(_problem("ORPHAN_PERFORMANCE", orphan, F.lit("the loan has no clean origination row")))
    return rows.withColumn("problems", F.array_compact(F.array(*problems)))


def usable_rows(rows: DataFrame) -> DataFrame:
    return rows.where(F.size("problems") == 0)


def quarantine_rows(rows: DataFrame) -> DataFrame:
    return (
        rows.where(F.size("problems") > 0)
        .withColumn("problem", F.explode("problems"))
        .withColumns({"rule_id": F.col("problem.rule_id"), "reason": F.col("problem.reason")})
        .select(*COLUMNS)
    )


def _problem(tag: str, condition: Column, detail: Column) -> Column:
    return _entry(find_rule(tag).rule_id, condition, F.concat(F.lit(f"{tag}: "), detail))


def _conversion_problem(condition: Column) -> Column:
    """INVALID_NUMBER and INVALID_DATE belong to one rule, so they share one quarantine row."""
    parts = [
        F.when(F.size(names) > 0, F.concat(F.lit(f"{tag}: "), F.array_join(names, ", ")))
        for tag, names in (("INVALID_NUMBER", "invalid_numbers"), ("INVALID_DATE", "invalid_dates"))
    ]
    return _entry(find_rule("INVALID_NUMBER").rule_id, condition, F.concat_ws("; ", *parts))


def _entry(rule_id: str, condition: Column, reason: Column) -> Column:
    return F.when(condition, F.struct(F.lit(rule_id).alias("rule_id"), reason.alias("reason")))
