"""Every blocking check of Silver and Gold finds the mistake it was made for (Technical Design §6.10 and §6.11).

Each case changes one table of a complete run and runs one check. Nothing is stored: the changed table and the new
records exist in memory only.
"""

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from pathlib import Path

import pytest
from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import StructType

from conftest import context_in
from crp.checks import check_gold, check_silver, gold_totals
from crp.checks.check import BLOCK, run_checks
from crp.checks.records import DQ_RESULT, RECONCILIATION, RUN_INPUT
from crp.checks.silver_counts import loans_without_months
from crp.common.context import Context
from crp.common.errors import CheckFailed
from crp.common.tables import Tables
from crp.gold.sql_files import make_views, view_name

Change = Callable[[DataFrame], DataFrame]
ORIGINATION, PERFORMANCE = "silver.loan_origination", "silver.loan_performance"
CENT = Decimal("0.01")


class ChangedTables(Tables):
    """The tables of the complete run, one of them changed. New rows are kept in memory."""

    def __init__(self, ctx: Context, table: str, change: Change) -> None:
        super().__init__(ctx.spark, ctx.storage)
        self.added: dict[str, list[Mapping[str, object]]] = {}
        self._table = table
        self._change = change

    def read(self, name: str, vintages: Iterable[int] | None = None) -> DataFrame:
        rows = super().read(name)
        if name == self._table:
            rows = self._change(rows)
        return rows if vintages is None else rows.where(F.col("vintage").isin(list(vintages)))

    def append(self, name: str, rows: list[Mapping[str, object]], schema: StructType) -> None:
        self.added.setdefault(name, []).extend(rows)


def one(condition: str, *order: str) -> Change:
    """Return only the first row that meets a condition."""
    return lambda rows: rows.where(condition).orderBy(*(order or rows.columns[:2])).limit(1)


def without(chosen: Change) -> Change:
    return lambda rows: rows.exceptAll(chosen(rows))


def twice(chosen: Change) -> Change:
    return lambda rows: rows.unionAll(chosen(rows))


def set_in(chosen: Change, **values: str) -> Change:
    """Change columns of the chosen rows. Every value is a SQL expression."""
    return lambda rows: without(chosen)(rows).unionByName(
        chosen(rows).withColumns({name: F.expr(sql).cast(rows.schema[name].dataType) for name, sql in values.items()})
    )


def is_curve(age: int, segment: int = 0) -> Change:
    return one(f"vintage = 2015 AND segment_key = {segment} AND loan_age = {age}")


a_loss = one("actual_loss > 0 AND exit_code = '09'")
a_measure = one("vintage = 2015 AND measure = 'active_loans'")

SILVER = {
    "a record is lost": ("record_coverage", check_silver.record_coverage, PERFORMANCE, without(one("line_no = 9"))),
    "a loan ID is empty": (
        "dq_key_present",
        check_silver.quarantine_rules,
        PERFORMANCE,
        set_in(one("line_no = 9"), loan_id="NULL"),
    ),
    "a record is there twice": (
        "dq_unique_records",
        check_silver.quarantine_rules,
        PERFORMANCE,
        twice(one("line_no = 9")),
    ),
    "a loan is lost": ("dq_has_origination", check_silver.quarantine_rules, ORIGINATION, without(one("line_no = 1"))),
    "a loss differs by one cent": (
        "loss_integrity",
        check_silver.loss_integrity,
        PERFORMANCE,
        set_in(a_loss, actual_loss="actual_loss + 0.01"),
    ),
    "a loss moves to another code": (
        "loss_integrity",
        check_silver.loss_integrity,
        PERFORMANCE,
        set_in(a_loss, exit_code="'15'"),
    ),
    "a code stays as a number": (
        "missing_codes",
        check_silver.missing_codes,
        ORIGINATION,
        set_in(one("fico_missing_reason = 'not_available'"), fico="9999", fico_missing_reason="NULL"),
    ),
    "a forbearance plan is lost": (
        "forbearance_records",
        check_silver.forbearance_records,
        PERFORMANCE,
        set_in(one("assistance_plan = 'F'"), assistance_plan="NULL"),
    ),
    "a column that is left out has values": (
        "vantage_score_unused",
        check_silver.unused_columns,
        "bronze.loan_origination_raw",
        lambda rows: rows.withColumn("raw_line", F.regexp_replace("raw_line", r"\|9999(\|[^|]*)?$", "|700$1")),
    ),
}
GOLD = {
    "a row is there twice": ("unique_rows", check_gold.unique_rows, "gold.agg_exit", twice(one("vintage = 2015"))),
    "a table is empty": ("unique_rows", check_gold.unique_rows, "gold.agg_state_month", lambda rows: rows.limit(0)),
    "a key is empty": ("unique_rows", check_gold.unique_rows, "gold.fact_exit", set_in(one("TRUE"), loan_key="NULL")),
    "two loans have the same key": (
        "loan_key_unique",
        check_gold.unique_rows,
        "gold.dim_loan",
        lambda rows: set_in(one("vintage = 2015"), loan_key=str(rows.agg(F.max("loan_key")).first()[0]))(rows),
    ),
    "a loan is not in the dimension": (
        "dq_references",
        check_gold.references,
        "gold.dim_loan",
        without(one("vintage = 2015")),
    ),
    "a month is not in the dimension": (
        "dq_references",
        check_gold.references,
        "gold.dim_month",
        without(one("month_key = '2016-06-01'")),
    ),
    "a state is not in the dimension": (
        "dq_references",
        check_gold.references,
        "gold.dim_state",
        without(one("state_key = 'CA'")),
    ),
    "a loan-month is lost": (
        "facts_equal_silver",
        gold_totals.equal_totals,
        "gold.fact_loan_month",
        without(one("exit_code IS NOT NULL")),
    ),
    "a loss is wrong by one cent": (
        "loss_equals_silver",
        gold_totals.equal_totals,
        "gold.fact_loss",
        set_in(a_loss, actual_loss="actual_loss - 0.01"),
    ),
    "a group has too much loss": (
        "group_totals",
        gold_totals.equal_totals,
        "gold.agg_loss_segment",
        set_in(one("segment_key = 3 AND measure = 'total_loss'"), numerator="numerator + 0.01"),
    ),
    "the groups of the curve do not add up": (
        "group_totals",
        gold_totals.equal_totals,
        "gold.agg_default_curve",
        set_in(is_curve(age=40, segment=3), numerator="numerator + 1"),
    ),
    "a default is lost": (
        "default_totals",
        gold_totals.equal_totals,
        "gold.fact_default",
        without(one("vintage = 2015")),
    ),
    "a default has the wrong outcome": (
        "default_totals",
        gold_totals.equal_totals,
        "gold.agg_default_outcome",
        set_in(one("outcome = 'unresolved: RA' AND numerator > 0"), outcome="'recovered and still active'"),
    ),
    "an exit is counted twice": (
        "exit_totals",
        gold_totals.equal_totals,
        "gold.agg_exit",
        set_in(one("vintage = 2015 AND exit_code = '01'"), numerator="numerator + 1"),
    ),
    "an active loan is not counted": (
        "active_totals",
        gold_totals.equal_totals,
        "gold.agg_delinquency_month",
        set_in(a_measure, numerator="numerator - 1"),
    ),
    "more loans are 90 than 30 days late": (
        "delinquency_order",
        check_gold.order_of_measures,
        "gold.agg_delinquency_month",
        set_in(one("measure = 'rate_90_plus_loans' AND numerator > 0"), numerator="denominator"),
    ),
    "a month has no 30+ rate": (
        "delinquency_order",
        check_gold.order_of_measures,
        "gold.agg_state_month",
        without(one("measure = 'rate_30_plus_loans'")),
    ),
    "the curve falls": (
        "curve_never_falls",
        check_gold.order_of_measures,
        "gold.agg_default_curve",
        set_in(is_curve(age=60), numerator="0"),
    ),
    "the curve changes its denominator": (
        "curve_denominator",
        check_gold.order_of_measures,
        "gold.agg_default_curve",
        set_in(is_curve(age=60), denominator="denominator - 1"),
    ),
    "a loss has no balance": (
        "loss_balance_known",
        check_gold.order_of_measures,
        "gold.fact_loss",
        set_in(a_loss, removal_upb="NULL"),
    ),
    "a state loses its loans": (
        "state_totals",
        check_gold.state_totals,
        "gold.agg_state_month",
        without(one("state_key = 'CA' AND measure = 'active_loans'")),
    ),
    "an unemployment rate is lost": (
        "economic_match",
        check_gold.economic_match,
        "gold.agg_state_month",
        set_in(one("state_key = 'CA' AND measure = 'unemployment_rate' AND value IS NOT NULL"), value="NULL"),
    ),
    "a measure comes from another run": (
        "origin",
        check_gold.origin,
        "gold.agg_exit",
        set_in(one("vintage = 2015"), run_id="'an-older-run'"),
    ),
    "a source file has no checksum": (
        "origin",
        check_gold.origin,
        RUN_INPUT,
        set_in(one("vintage = 2015 AND file_type = 'performance'"), checksum="NULL"),
    ),
}


# Check -> the test cases of the Technical Design that need it.
TEST_CASES = {
    "record_coverage": (19,),
    "dq_unique_records": (19,),
    "loss_integrity": (15,),
    "missing_codes": (13,),
    "forbearance_records": (24,),
    "unique_rows": (14,),
    "loss_equals_silver": (15,),
    "group_totals": (3, 17, 23, 25),
    "default_totals": (14, 23, 30),
    "exit_totals": (29,),
    "active_totals": (16,),
    "delinquency_order": (16,),
    "curve_denominator": (17,),
    "economic_match": (18,),
    "origin": (20, 32),
}


def with_test_cases(cases: Mapping[str, tuple]) -> list[object]:
    return [
        pytest.param(case, marks=[pytest.mark.tc(number) for number in TEST_CASES.get(name, ())])
        for case, (name, *_) in cases.items()
    ]


@pytest.fixture(scope="module")
def gold_views(built_home: Path) -> list[str]:
    """The names of the views that check-gold reads. They are made once, because this takes some seconds."""
    names: list[str] = []

    def make_and_remember(ctx: Context, tables: Iterable[str], *more: object) -> None:
        names.extend(tables)
        make_views(ctx, tables, *more)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(check_gold, "run_checks", lambda *_: None)
        patch.setattr(check_gold, "make_views", make_and_remember)
        check_gold.run(context_in(built_home, run_id="built-1"))
    return names


def failed(tables: ChangedTables) -> set[str]:
    return {row["name"] for row in tables.added[DQ_RESULT] if row["severity"] == BLOCK and not row["passed"]}


@pytest.mark.parametrize("case", with_test_cases(SILVER))
def test_a_mistake_in_silver_stops_the_run(built: Context, case: str) -> None:
    name, check, table, change = SILVER[case]
    built.tables = ChangedTables(built, table, change)
    with pytest.raises(CheckFailed, match=f"blocking checks of layer silver failed.*{name}: "):
        run_checks(built, "silver", [check])
    assert name in failed(built.tables)


@pytest.mark.parametrize("case", with_test_cases(GOLD))
def test_a_mistake_in_gold_stops_the_run(built: Context, gold_views: list[str], case: str) -> None:
    name, check, table, change = GOLD[case]
    built.tables = ChangedTables(built, table, change)
    try:
        if table in gold_views:
            make_views(built, [table])
        with pytest.raises(CheckFailed, match=f"blocking checks of layer gold failed.*{name}: "):
            run_checks(built, "gold", [check])
        assert name in failed(built.tables)
    finally:
        if table in gold_views:
            Tables(built.spark, built.storage).read(table).createOrReplaceTempView(view_name(table))


def test_every_blocking_check_has_a_case(built: Context) -> None:
    """The checks of the economic tables have their cases in test_economic_tables.py."""
    is_wanted = "kind = 'check' AND severity = 'block' AND layer IN ('silver', 'gold')"
    stored = built.tables.read(DQ_RESULT).where(is_wanted)
    names = {row["name"] for row in stored.select("name").distinct().collect()}
    economic = {name for name in names if name.startswith(("dq_unemployment_", "dq_mortgage_rate_"))}
    assert names - economic == {case[0] for case in (*SILVER.values(), *GOLD.values())}


def test_a_difference_is_stored_with_both_sides(built: Context) -> None:
    """The reader sees what was compared and by how much it differs, without any loan."""
    built.tables = ChangedTables(built, *SILVER["a loss differs by one cent"][2:])
    with pytest.raises(CheckFailed, match=r"Different: Actual Loss for \d{4} exit code 09. Both sides are in ops"):
        run_checks(built, "silver", [check_silver.loss_integrity])
    (wrong,) = [row for row in built.tables.added[RECONCILIATION] if not row["passed"]]
    assert (wrong["control"], wrong["item"], wrong["difference"]) == ("CTL-03", "exit code 09", -CENT)
    assert wrong["left_value"] + CENT == wrong["right_value"]


def test_a_check_that_crashes_has_not_passed(built: Context) -> None:
    """The other checks still run, so one run shows every problem."""
    built.tables = ChangedTables(built, "silver.loan_origination", lambda rows: rows.drop("fico"))
    checks = [check_silver.missing_codes, check_silver.record_coverage]
    with pytest.raises(CheckFailed, match=r"1 blocking checks .* missing_codes: The check could not run"):
        run_checks(built, "silver", checks)
    assert [row["name"] for row in built.tables.added[DQ_RESULT]] == ["missing_codes", "record_coverage"]


def test_a_warning_does_not_stop_the_run(built: Context) -> None:
    """The planted cases of 2007 give warnings, and the run still finished."""
    results = built.tables.read(DQ_RESULT)
    warnings = {row["name"] for row in results.where("severity = 'warn' AND NOT passed AND kind = 'check'").collect()}
    assert warnings >= {"dq_loss_code", "dq_exit_last", "dq_loss_parts", "dq_known_codes", "dq_status_step"}
    assert results.where("severity = 'block' AND NOT passed AND kind = 'check'").count() == 0


def test_a_loan_without_any_month_is_a_warning(built: Context) -> None:
    """The loan counts once, however many months it had."""
    (before,) = loans_without_months(built)
    loan_id = built.tables.read(PERFORMANCE, [2015]).groupBy("loan_id").count().where("count > 1").first()["loan_id"]
    built.tables = ChangedTables(built, PERFORMANCE, lambda rows: rows.where(F.col("loan_id") != loan_id))
    (after,) = loans_without_months(built)
    assert (after.failed - before.failed, after.checked, after.passed) == (1, before.checked, False)


def test_no_result_quotes_a_loan(built: Context) -> None:
    texts = [row["detail"] for row in built.tables.read(DQ_RESULT).select("detail").collect()]
    assert texts
    assert [text for text in texts if text and ("|" in text or "Q199" in text)] == []


def test_a_rate_above_100_percent_is_a_warning(built: Context, gold_views: list[str]) -> None:
    """A negative balance can cause it, and that is a value of the source (VAL-06)."""
    change = set_in(one("measure = 'rate_90_plus_balance' AND value IS NOT NULL"), value="1.2")
    built.tables = ChangedTables(built, "gold.agg_delinquency_month", change)
    make_views(built, ["gold.agg_delinquency_month"])
    try:
        run_checks(built, "gold", [check_gold.order_of_measures])
    finally:
        Tables(built.spark, built.storage).read("gold.agg_delinquency_month").createOrReplaceTempView(
            "agg_delinquency_month"
        )
    (warning,) = [row for row in built.tables.added[DQ_RESULT] if row["name"] == "rate_range"]
    assert (warning["passed"], warning["severity"], warning["failed"]) == (False, "warn", 1)


def test_a_vintage_without_a_rate_at_the_comparison_age_is_a_warning(built: Context, gold_views: list[str]) -> None:
    built.tables = ChangedTables(
        built, "gold.agg_default_curve", lambda rows: rows.where("vintage <> 2020 OR loan_age < 60")
    )
    make_views(built, ["gold.agg_default_curve"])
    try:
        run_checks(built, "gold", [check_gold.comparison_age])
    finally:
        Tables(built.spark, built.storage).read("gold.agg_default_curve").createOrReplaceTempView("agg_default_curve")
    results = {row["vintage"]: (row["passed"], row["detail"]) for row in built.tables.added[DQ_RESULT]}
    assert results[2020] == (False, "0 of 8 groups have a rate at age 60")
    assert results[2007][0]
