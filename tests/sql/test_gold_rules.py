"""The SQL of the Gold layer on a few loans that the made-up files do not have.

All cases are in one small world, because every SQL file takes about half a second.
"""

from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pyspark.sql import SparkSession

from conftest import context_in
from crp.gold.grains import DIMENSIONS, ECONOMY, LOAN_FACTS, MEASURES
from crp.gold.sql_files import select_from_file

Row = dict[str, Any]
Find = Callable[..., Row]

LOAN = """loan_id string, vintage int, fico int, ltv int, state string, first_payment_month date"""
MONTH = """loan_id string, vintage int, report_month date, status_code string, months_delinquent int,
    loan_age_calc int, current_upb decimal(14,2), assistance_plan string, plan_available boolean, exit_code string,
    exit_date date, actual_loss decimal(14,2), removal_upb decimal(14,2), error_tags array<string>"""


def month(year: int, number: int) -> date:
    return date(year, number, 1)


def row(year: int, number: int, age: int, status: str = "00", **more: object) -> Row:
    """One monthly record. An exit row has no balance left."""
    values = {
        "report_month": month(year, number),
        "status_code": status,
        "months_delinquent": int(status) if status.isdigit() else None,
        "loan_age_calc": age,
        "current_upb": Decimal(0 if "exit_code" in more else 1000),
        "plan_available": year >= 2014,
        "error_tags": [],
    }
    return values | more


def loss(code: str, amount: int | None, balance: int = 500) -> Row:
    amounts = {"actual_loss": None if amount is None else Decimal(amount), "removal_upb": Decimal(balance)}
    return {"exit_code": code} | amounts


# Loan -> what differs from a clean loan of 2007, and its months.
LOANS = {
    "goes on after the exit": ({}, [row(2008, 1, 11, "05", **loss("09", 100)), row(2008, 2, 12)]),
    "ends twice": ({}, [row(2008, 1, 11, **loss("01", None)), row(2008, 3, 13, "04", **loss("03", 0))]),
    "defaults before its first payment": ({}, [row(2007, 1, -1, "03"), row(2007, 2, 0, "00")]),
    "has no months": ({}, []),
    "ends with a code that is not listed": ({}, [row(2008, 1, 11, **loss("77", None))]),
    "makes a gain": ({}, [row(2008, 1, 11, "06", **loss("02", -40))]),
    "ends without a loss": ({}, [row(2008, 1, 11, "06", **loss("09", None))]),
    "has no state": ({"state": None}, [row(2020, 4, 158)]),
    "has a state that is not listed": ({"state": "QQ"}, [row(2020, 4, 158)]),
    "is in Texas": ({"state": "TX"}, [row(2020, 4, 158, "01")]),
    "is in a month without a known status": ({}, [row(2012, 5, 63, "XX")]),
    "is an acquired property": ({}, [row(2012, 5, 63, "RA")]),
    "recovers": ({}, [row(2014, 1, 83, "03", assistance_plan="F"), row(2014, 2, 84)]),
    # The vintage 2020 has no default, no exit and no loss.
    "is old enough": (
        {"vintage": 2020, "first_payment_month": month(2021, 1)},
        [row(2021, 1, 1), row(2026, 6, 66)],
    ),
    "is two months younger": (
        {"vintage": 2020, "first_payment_month": month(2021, 3), "fico": None},
        [row(2026, 6, 64)],
    ),
}


@pytest.fixture(scope="module")
def find(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> Find:
    """Run every file of sql/gold on the loans above. Return a function that finds one row of a result."""
    ctx = context_in(tmp_path_factory.mktemp("sql"))
    names = [name.strip() for name in LOAN.replace("\n", " ").split(",")]
    clean = {"vintage": 2007, "fico": 720, "ltv": 75, "state": "CA", "first_payment_month": month(2007, 3)}
    loans = [clean | own | {"loan_id": loan} for loan, (own, _) in LOANS.items()]
    months = [
        record | {"loan_id": loan, "vintage": own.get("vintage", 2007)}
        for loan, (own, records) in LOANS.items()
        for record in records
    ]
    assert len(names) == len(loans[0])

    def view(name: str, columns: str, rows: Iterable[Row]) -> None:
        spark.createDataFrame(list(rows), columns).createOrReplaceTempView(name)

    view("silver_loan_origination", LOAN, loans)
    view("silver_loan_performance", MONTH, months)
    view(
        "silver_state_unemployment",
        "state_code string, month date, unemployment_rate decimal(4,1)",
        [{"state_code": "TX", "month": month(2020, 4), "unemployment_rate": Decimal("12.8")}],
    )
    view(
        "silver_mortgage_rate_week",
        "week_date date, mortgage_rate decimal(5,2)",
        [
            {"week_date": date(2020, 4, 2), "mortgage_rate": Decimal("3.33")},
            {"week_date": date(2020, 4, 9), "mortgage_rate": Decimal("3.34")},
            {"week_date": date(2020, 4, 16), "mortgage_rate": None},
        ],
    )
    view(
        "listed_states",
        "state_key string, state_name string, has_unemployment_series boolean",
        [
            {"state_key": key, "state_name": name, "has_unemployment_series": True}
            for key, name in (("CA", "California"), ("TX", "Texas"))
        ],
    )
    results = {}
    for name in (*DIMENSIONS, *LOAN_FACTS, *ECONOMY, *MEASURES):
        result = select_from_file(ctx, f"gold/{name}")
        rows = result.collect()
        spark.createDataFrame(rows, result.schema).createOrReplaceTempView(name)
        results[name] = [found.asDict() for found in rows]
    loan_keys = {found["loan_id"]: found["loan_key"] for found in results["dim_loan"]}

    def find_row(table: str, **where: object) -> Row:
        if "loan" in where:
            where["loan_key"] = loan_keys[where.pop("loan")]
        rows = [found for found in results[table] if all(found[name] == value for name, value in where.items())]
        assert len(rows) == 1, f"{len(rows)} rows of {table} for {where}"
        return rows[0]

    return find_row


def test_a_row_after_the_exit_does_not_undo_it(find: Find) -> None:
    exit_row = find("fact_exit", loan="goes on after the exit")
    assert (exit_row["exit_code"], exit_row["exit_month"]) == ("09", month(2008, 1))
    assert find("fact_default", loan="goes on after the exit")["outcome"] == "ended with a qualifying loss"
    # The row itself has no exit code, so it counts as active in its own month.
    assert find("agg_delinquency_month", vintage=2007, month_key=month(2008, 2), measure="active_loans")["value"] == 1


@pytest.mark.tc(29)
def test_the_last_exit_counts(find: Find) -> None:
    exit_row = find("fact_exit", loan="ends twice")
    assert (exit_row["exit_code"], exit_row["exit_month"]) == ("03", month(2008, 3))


@pytest.mark.tc(2)
def test_a_default_before_age_1_counts_from_age_1(find: Find) -> None:
    assert find("fact_default", loan="defaults before its first payment")["default_loan_age"] == -1
    assert find("agg_default_curve", vintage=2007, segment_key=0, loan_age=1)["numerator"] == 1


@pytest.mark.tc(17)
@pytest.mark.tc(29)
def test_a_loan_without_months_stays_in_the_denominator(find: Find) -> None:
    loans = sum("vintage" not in own for own, _ in LOANS.values())
    assert find("fact_exit", loan="has no months")["exit_code"] == "not ended"
    assert find("agg_default_curve", vintage=2007, segment_key=0, loan_age=1)["denominator"] == loans
    assert find("agg_default_curve", vintage=2007, segment_key=2, loan_age=60)["denominator"] == loans


@pytest.mark.tc(29)
def test_a_code_that_is_not_listed_keeps_its_loans(find: Find) -> None:
    assert find("dim_exit_code", exit_code="77")["exit_name"] == "not in the user guide"
    assert find("agg_exit", vintage=2007, exit_code="77")["value"] == 1
    assert find("agg_exit", vintage=2020, exit_code="77")["value"] == 0


@pytest.mark.tc(28)
def test_a_missing_loss_is_not_a_loss_of_0(find: Find) -> None:
    """Losses 100, 0 and -40, and one loan without a value."""

    def measure(name: str) -> Row:
        return find("agg_loss_segment", vintage=2007, segment_key=0, loss_type="main", measure=name)

    assert (measure("total_loss")["value"], measure("total_loss")["loans_behind"]) == (60, 3)
    assert measure("average_loss")["value"] == 20
    assert measure("severity")["value"] == Decimal("0.04")
    assert measure("credit_exits_without_loss")["value"] == 1
    # A loss of 0 or a gain has not led to a loss.
    led_to_loss = [
        find("fact_default", loan=loan)["led_to_loss"] for loan in ("ends twice", "makes a gain", "ends without a loss")
    ]
    assert led_to_loss == [False, False, False]
    assert find("fact_default", loan="ends without a loss")["outcome"] == "ended, loss not available"


@pytest.mark.tc(18)
def test_a_state_that_is_missing_or_not_listed_keeps_its_loans(find: Find) -> None:
    for state in ("not available", "QQ"):
        assert find("dim_state", state_key=state)["state_name"] == "not in the list of states"
        assert find("agg_state_month", state_key=state, measure="active_loans")["value"] == 1
        assert find("agg_state_month", state_key=state, measure="unemployment_rate")["value"] is None
        # The mortgage rate is national. An empty week does not count in the average of the month.
        assert find("agg_state_month", state_key=state, measure="mortgage_rate")["value"] == Decimal("0.033350")
    texas = find("agg_state_month", state_key="TX", measure="unemployment_rate")
    assert (texas["value"], texas["numerator"], texas["loans_behind"]) == (Decimal("0.128"), None, 0)


@pytest.mark.tc(16)
def test_a_month_without_any_known_status_has_no_rate(find: Find) -> None:
    where = {"vintage": 2007, "month_key": month(2012, 5)}
    assert find("agg_delinquency_month", **where, measure="active_loans")["value"] == 2
    assert find("agg_delinquency_month", **where, measure="loans_xx")["value"] == 1
    assert find("agg_delinquency_month", **where, measure="loans_ra")["value"] == 1
    for measure in ("rate_30_plus_loans", "rate_90_plus_loans", "rate_30_plus_balance", "rate_90_plus_balance"):
        rate = find("agg_delinquency_month", **where, measure=measure)
        assert (rate["numerator"], rate["denominator"], rate["value"]) == (0, 0, None)
        assert rate["low_observations"]


def test_a_vintage_without_defaults_has_zeros_and_no_averages(find: Find) -> None:
    for segment in range(8):
        where = {"vintage": 2020, "segment_key": segment, "loss_type": "main"}
        assert find("agg_loss_segment", **where, measure="total_loss")["value"] == 0
        assert find("agg_loss_segment", **where, measure="average_loss")["value"] is None
        assert find("agg_loss_segment", **where, measure="severity")["value"] is None
    assert find("agg_default_curve", vintage=2020, segment_key=0, loan_age=60)["value"] == 0
    # No loan has a high LTV, so there is nothing to divide by.
    empty_group = find("agg_default_curve", vintage=2020, segment_key=4, loan_age=60)
    assert (empty_group["denominator"], empty_group["value"]) == (0, None)
    assert find("agg_default_outcome", vintage=2020, default_year=2021, outcome="unresolved: XX")["value"] == 0


@pytest.mark.tc(2)
def test_an_age_is_complete_when_every_loan_of_the_vintage_can_have_it(find: Find) -> None:
    """At the cut-off of June 2026 one loan is 66 months old and the other one 64 (decision O1)."""
    ages = {
        age: find("agg_default_curve", vintage=2020, segment_key=0, loan_age=age)["loans_below_age"]
        for age in (60, 64, 65, 66)
    }
    assert ages == {60: 0, 64: 0, 65: 1, 66: 1}
    assert find("agg_default_curve", vintage=2020, segment_key=0, loan_age=64)["age_complete"]
    assert not find("agg_default_curve", vintage=2020, segment_key=0, loan_age=65)["age_complete"]
    # TR-05 asks for every loan in the vintage. So the younger loan also decides for the group without it.
    groups = {key: find("agg_default_curve", vintage=2020, segment_key=key, loan_age=65) for key in (2, 7)}
    assert {key: row["loans_below_age"] for key, row in groups.items()} == {2: 0, 7: 1}
    assert [row["age_complete"] for row in groups.values()] == [False, False]


@pytest.mark.tc(24)
def test_a_default_in_the_first_month_with_a_plan(find: Find) -> None:
    default = find("fact_default", loan="recovers")
    assert (default["forbearance_group"], default["outcome"]) == ("during forbearance", "recovered and still active")
    before_2014 = find("fact_default", loan="goes on after the exit")
    assert before_2014["forbearance_group"] == "not available"
    year = {"vintage": 2007, "measure": "loans_in_forbearance"}
    assert find("agg_forbearance_year", **year, year=2014, forbearance_group="in forbearance")["value"] == 1
    assert find("agg_forbearance_year", **year, year=2012, forbearance_group="not available")["value"] is None
