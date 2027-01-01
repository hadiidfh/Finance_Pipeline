"""What the rules found in Silver: numbers per tag and transformation, and the warnings that follow from them.

Nothing here stops a run (build specification §8: warn). The owner reads the numbers in ops.dq_result and in the report.
"""

from collections.abc import Iterable, Iterator, Mapping

from pyspark.sql import Column, Row, Window
from pyspark.sql import functions as F

from crp.checks.check import INFO, WARN, Check
from crp.common.context import Context
from crp.silver.build_silver import LOAN_TABLES, ORIGINATION, PERFORMANCE
from crp.silver.quarantine import QUARANTINE
from crp.silver.rules import find_rule, load_rules, tag_rules

# Warnings that repeat a tag: check, table and tags (Technical Design §6.10).
_WARNINGS = (
    ("dq_loss_code", PERFORMANCE, ("LOSS_WRONG_CODE",)),
    ("dq_exit_last", PERFORMANCE, ("ROW_AFTER_EXIT",)),
    ("dq_loss_parts", PERFORMANCE, ("LOSS_PARTS_MISMATCH",)),
    ("dq_known_codes", PERFORMANCE, ("STATUS_NOT_LISTED", "EXIT_CODE_NOT_LISTED", "CATEGORY_MISMATCH")),
    ("dq_known_codes", ORIGINATION, ("CATEGORY_MISMATCH",)),
)


def tag_counts(ctx: Context) -> list[Check]:
    """Count the rows of every tag, also when there are none, and warn where the design asks for it."""
    results = []
    for kind, table in LOAN_TABLES.items():
        rules = tag_rules(kind)
        conditions = {rule.tag: F.array_contains("error_tags", rule.tag) for rule in rules}
        for vintage, rows, counts in _count(ctx, table, conditions):
            results += [
                Check(
                    rule.tag,
                    rule.rule_id,
                    rule.severity.lower(),
                    passed=True,
                    detail=f"{counts[rule.tag]} of {rows} rows have this tag",
                    table_name=table,
                    vintage=vintage,
                    failed=counts[rule.tag],
                    checked=rows,
                    kind="tag",
                )
                for rule in rules
            ]
            results += _warnings(table, vintage, rows, counts)
    return results


def _warnings(table: str, vintage: int, rows: int, counts: Row) -> Iterator[Check]:
    for name, warned_table, tags in _WARNINGS:
        if warned_table == table:
            found = {tag: counts[tag] for tag in tags}
            detail = ", ".join(f"{tag} {number}" for tag, number in found.items()) + f" of {rows} rows"
            rule = ", ".join(dict.fromkeys(find_rule(tag).rule_id for tag in tags))
            failed = sum(found.values())
            yield Check(name, rule, WARN, failed == 0, detail, table, vintage, failed=failed, checked=rows)


def status_steps(ctx: Context) -> list[Check]:
    """Warn when more monthly steps than expected rise by two or more (BRL-06, ASM-05)."""
    history = Window.partitionBy("vintage", "loan_id").orderBy("report_month")
    follows = F.lag("report_month").over(history) == F.add_months("report_month", -1)
    both_are_numbers = F.col("months_delinquent").isNotNull() & F.lag("months_delinquent").over(history).isNotNull()
    steps = (
        ctx.tables.read(PERFORMANCE, ctx.vintages)
        .withColumns({"is_step": follows & both_are_numbers, "is_jump": F.array_contains("error_tags", "STATUS_JUMP")})
        .groupBy("vintage")
        .agg(F.count_if("is_step").alias("steps"), F.count_if("is_jump").alias("jumps"))
    )
    limit = ctx.settings.limits.status_jump_share
    results = []
    for vintage, checked, failed in steps.orderBy("vintage").collect():
        share = failed / checked if checked else 0
        detail = f"{failed} of {checked} monthly steps rise by two or more: {share:.4%}, the limit is {limit:.2%}"
        facts = {"table_name": PERFORMANCE, "vintage": vintage, "failed": failed, "checked": checked}
        results.append(Check("dq_status_step", "BUS-01, BRL-06, ASM-05", WARN, share <= limit, detail, **facts))
    return results


def value_ranges(ctx: Context) -> list[Check]:
    """Warn about a FICO or DTI outside the published range. The rules have no tag for it, so it is only counted."""
    limits = {"fico": find_rule("FICO_MISSING"), "dti": find_rule("DTI_MISSING")}
    outside = {name: ~F.col(name).between(*rule.limit["valid"]) for name, rule in limits.items()}
    results = []
    for vintage, rows, counts in _count(ctx, ORIGINATION, outside):
        failed = sum(counts[name] for name in outside)
        found = (f"{name} outside {limits[name].limit['valid']}: {counts[name]}" for name in outside)
        detail = f"{', '.join(found)} of {rows} loans"
        rule = ", ".join(rule.rule_id for rule in limits.values())
        results.append(
            Check("dq_value_ranges", rule, WARN, failed == 0, detail, ORIGINATION, vintage, failed=failed, checked=rows)
        )
    return results


def loans_without_months(ctx: Context) -> list[Check]:
    """Warn about clean loans without any monthly record. They count as original loans that have not ended."""
    loans = ctx.tables.read(ORIGINATION, ctx.vintages).select("vintage", "loan_id")
    # One row per loan is enough. Otherwise Spark keeps every monthly row in memory to compare with it.
    with_months = ctx.tables.read(PERFORMANCE, ctx.vintages).select("vintage", "loan_id").distinct()
    failed, checked = loans.join(with_months, ["vintage", "loan_id"], "left_anti").count(), loans.count()
    detail = f"{failed} of {checked} loans have no monthly record"
    return [
        Check("dq_has_performance", "FR-16", WARN, failed == 0, detail, ORIGINATION, failed=failed, checked=checked)
    ]


def quarantine_counts(ctx: Context) -> list[Check]:
    """Count the quarantined records per rule and vintage, also when there are none."""
    groups = ctx.tables.read(QUARANTINE, ctx.vintages).groupBy("rule_id", "vintage")
    records = {(row[0], row[1]): row[2] for row in groups.agg(F.count_distinct("record_key")).collect()}
    tags: dict[str, list[str]] = {}
    for rule in load_rules():
        if rule.action in ("reject", "quarantine"):
            tags.setdefault(rule.rule_id, []).append(rule.tag)
    results = []
    for vintage in ctx.vintages:
        for rule_id, names in tags.items():
            number = records.get((rule_id, vintage), 0)
            facts = {"vintage": vintage, "failed": number, "kind": "quarantine"}
            detail = f"{number} records in the quarantine"
            results.append(Check(", ".join(names), rule_id, "error", True, detail, QUARANTINE, **facts))
    return results


def transformation_counts(ctx: Context) -> list[Check]:
    """Count the rows that each transformation rule changed (build specification §7.2)."""
    results = []
    for table, changes in _transformations().items():
        conditions = {rule: condition for rule, (_, condition) in changes.items()}
        for vintage, rows, counts in _count(ctx, table, conditions):
            for rule, (text, _) in changes.items():
                facts = {"vintage": vintage, "failed": counts[rule], "checked": rows, "kind": "transformation"}
                detail = f"{counts[rule]} of {rows} rows: {text}"
                results.append(Check(rule, rule, INFO, True, detail, table, **facts))
    return results


def _transformations() -> dict[str, dict[str, tuple[str, Column]]]:
    """Return for each table and rule what was done, and the condition of the rows where it was done."""
    col = F.col
    return {
        ORIGINATION: {
            "T-03": ("a code for not available became empty", _has_reason("not_available", *_CODED)),
            "T-04": ("DTI is not applicable, because it is a HARP loan", _has_reason("not_applicable_harp", "dti")),
            "T-11": ("the interest rate is impossible and became empty", _has_reason("out_of_range", "orig_rate")),
            "T-12": ("the seller got its standard name", col("seller_group") != col("seller_name")),
            "T-13": ("the metropolitan area is empty and got a reason", col("msa_missing_reason").isNotNull()),
        },
        PERFORMANCE: {
            "T-03": ("a code for not available became empty", _has_reason("not_available", "eltv")),
            "T-05": ("the status is no number", col("status_code").isNotNull() & col("months_delinquent").isNull()),
            "T-06": ("the calculated age differs from the source", col("loan_age_calc") != col("source_loan_age")),
            "T-07": ("the loss is missing and got a reason", col("loss_missing_reason").isNotNull()),
            "T-09": ("the assistance plan was not published yet", ~col("plan_available")),
            "T-10": ("the balance is rounded in the source", col("upb_is_rounded")),
            "T-11": ("the interest rate is impossible and became empty", _has_reason("out_of_range", "current_rate")),
            "T-12": ("the servicer got its standard name", col("servicer_group") != col("servicer_name")),
        },
    }


_CODED = """fico mi_pct cltv dti ltv units property_type num_borrowers first_time_homebuyer occupancy channel
    loan_purpose postal_code""".split()


def _has_reason(reason: str, *names: str) -> Column:
    """Return whether any of these columns is empty for this reason."""
    return F.greatest(F.lit(False), *(F.col(f"{name}_missing_reason") == reason for name in names))


def _count(ctx: Context, table: str, conditions: Mapping[str, Column]) -> Iterable[tuple[int, int, Row]]:
    """Give vintage, number of rows, and how many rows meet each condition. One pass over the table."""
    counts = (
        ctx.tables.read(table, ctx.vintages)
        .groupBy("vintage")
        .agg(F.count("*").alias("rows"), *(F.count_if(condition).alias(name) for name, condition in conditions.items()))
    )
    return [(row["vintage"], row["rows"], row) for row in counts.orderBy("vintage").collect()]


SILVER_COUNTS = (tag_counts, status_steps, value_ranges, loans_without_months, quarantine_counts, transformation_counts)
