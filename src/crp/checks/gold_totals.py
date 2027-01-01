"""What must be equal in Gold: pairs of sums per vintage, all calculated by one query (Technical Design §6.11)."""

from decimal import Decimal
from typing import NamedTuple

from crp.checks.check import Check
from crp.checks.reconcile import Comparison, compare
from crp.common.context import Context
from crp.silver.rules import find_rule


class Sum(NamedTuple):
    """One number per vintage: a Spark SQL expression over a view (src/crp/gold/sql_files.py)."""

    expression: str
    view: str


Pairs = dict[str, tuple[Sum, Sum]]

_LISTED_STATUS = r"^([0-9]{2}|RA|XX)$"
# One row per loan age: do the six segments and Unknown add up to All?
_CURVE_AGES = """
    SELECT
        vintage,
        loan_age,
        SUM(IF(segment_key = 0, numerator, 0)) = SUM(IF(segment_key > 0, numerator, 0))
        AND SUM(IF(segment_key = 0, denominator, 0)) = SUM(IF(segment_key > 0, denominator, 0)) AS adds_up
    FROM agg_default_curve
    GROUP BY vintage, loan_age"""


def equal_totals(ctx: Context) -> list[Check]:
    """Facts equal Silver, measures equal facts, and the groups of a measure add up to its total."""
    ctx.spark.sql(_CURVE_AGES).createOrReplaceTempView("ages_of_agg_default_curve")
    groups = _pairs()
    totals = _calculate(ctx, [total for _, pairs in groups.values() for pair in pairs.values() for total in pair])
    vintages = [row["vintage"] for row in ctx.spark.sql("SELECT DISTINCT vintage FROM dim_loan").collect()]
    results = []
    for check, (rule, pairs) in groups.items():
        comparisons = [
            Comparison(
                rule.partition(",")[0],
                check,
                vintage,
                name,
                left.view,
                totals.get((left, vintage), Decimal(0)),
                right.view,
                totals.get((right, vintage), Decimal(0)),
            )
            for vintage in sorted(vintages)
            for name, (left, right) in pairs.items()
        ]
        results.append(compare(ctx, check, rule, comparisons))
    return results


def _pairs() -> dict[str, tuple[str, Pairs]]:
    """Return check -> rule and what must be equal. A vintage without rows in a table has the sum 0."""
    loans, months = Sum("COUNT(*)", "silver_loan_origination"), Sum("COUNT(*)", "silver_loan_performance")
    defaults, main_loss = Sum("COUNT(*)", "fact_default"), _sum_if("loss_type = 'main'", "actual_loss", "fact_loss")
    code_15_loss = _sum_if("loss_type = 'code 15'", "actual_loss", "fact_loss")
    return {
        "facts_equal_silver": (
            "CTL-02, AC-24",
            {
                "loans": (loans, Sum("COUNT(*)", "dim_loan")),
                "loans, ended or not": (loans, Sum("COUNT(*)", "fact_exit")),
                "loan-months": (months, Sum("COUNT(*)", "fact_loan_month")),
                "loan-months with plan F": tuple(
                    Sum("COUNT_IF(assistance_plan = 'F')", view)
                    for view in ("silver_loan_performance", "fact_loan_month")
                ),
            },
        ),
        "loss_equals_silver": (
            "CTL-03, AC-15",
            {
                **{
                    f"loss of exit code {code}": tuple(
                        _sum_if(f"exit_code = '{code}'", "actual_loss", view)
                        for view in ("silver_loan_performance", "fact_loss")
                    )
                    for code in find_rule("LOSS_WRONG_CODE").limit["loss_codes"]
                },
                "main loss": (main_loss, _loss("= 0", "main", "total_loss")),
                "loss of code 15": (code_15_loss, _loss("= 0", "code 15", "total_loss")),
            },
        ),
        "group_totals": (
            "CTL-03, AC-03, AC-17",
            {
                **{
                    f"{measure}, {loss_type}": (_loss("= 0", loss_type, measure), _loss("> 0", loss_type, measure))
                    for loss_type, measure in (
                        ("main", "total_loss"),
                        ("main", "loans_with_loss"),
                        ("main", "credit_exits_without_loss"),
                        ("code 15", "total_loss"),
                        ("code 15", "loans_with_loss"),
                    )
                },
                "loan ages of the curve": (
                    Sum("COUNT(*)", "ages_of_agg_default_curve"),
                    Sum("COUNT_IF(adds_up)", "ages_of_agg_default_curve"),
                ),
            },
        ),
        "default_totals": (
            "CTL-02, AC-25, AC-30",
            {
                "defaults by outcome": (defaults, Sum("SUM(numerator)", "agg_default_outcome")),
                "defaults by forbearance group": (defaults, _forbearance("defaults")),
                "defaults in the curve": (defaults, _last_age("numerator")),
                "defaults that led to a loss": (
                    Sum("COUNT_IF(led_to_loss)", "fact_default"),
                    _forbearance("defaults_led_to_loss"),
                ),
                "net loss of the defaults": (main_loss, _forbearance("net_loss")),
                "unresolved defaults": (
                    _sum_if("outcome LIKE 'unresolved%'", "numerator", "agg_default_outcome"),
                    _last_age("unresolved_defaults"),
                ),
            },
        ),
        "exit_totals": ("AC-29", {"loans by exit code": (loans, Sum("SUM(numerator)", "agg_exit"))}),
        "active_totals": (
            "AC-16, BRL-14",
            {
                "active loans": (
                    Sum("COUNT_IF(exit_code IS NULL)", "fact_loan_month"),
                    _sum_if("measure = 'active_loans'", "numerator", "agg_delinquency_month"),
                ),
                # Active loans = denominator + XX + RA. Only a status that is not published can be left over.
                "active loans with another status": (
                    Sum(
                        f"COUNT_IF(exit_code IS NULL AND NOT COALESCE(status_code RLIKE '{_LISTED_STATUS}', FALSE))",
                        "fact_loan_month",
                    ),
                    Sum(
                        """SUM(CASE measure WHEN 'active_loans' THEN numerator WHEN 'loans_xx' THEN -numerator
                        WHEN 'loans_ra' THEN -numerator WHEN 'rate_30_plus_loans' THEN -denominator ELSE 0 END)""",
                        "agg_delinquency_month",
                    ),
                ),
            },
        ),
    }


def _sum_if(condition: str, column: str, view: str) -> Sum:
    return Sum(f"SUM(IF({condition}, {column}, 0))", view)


def _loss(segment: str, loss_type: str, measure: str) -> Sum:
    condition = f"segment_key {segment} AND loss_type = '{loss_type}' AND measure = '{measure}'"
    return _sum_if(condition, "numerator", "agg_loss_segment")


def _forbearance(measure: str) -> Sum:
    return _sum_if(f"measure = '{measure}'", "numerator", "agg_forbearance_year")


def _last_age(column: str) -> Sum:
    return Sum(f"MAX_BY({column}, loan_age) FILTER (WHERE segment_key = 0)", "agg_default_curve")


def _calculate(ctx: Context, sums: list[Sum]) -> dict[tuple[Sum, int], Decimal]:
    numbered = dict(enumerate(dict.fromkeys(sums)))
    query = " UNION ALL ".join(
        f"SELECT {number} AS number, vintage, CAST({total.expression} AS DECIMAL(20, 2)) AS total "
        f"FROM {total.view} GROUP BY vintage"
        for number, total in numbered.items()
    )
    return {(numbered[row["number"]], row["vintage"]): row["total"] for row in ctx.spark.sql(query).collect()}
