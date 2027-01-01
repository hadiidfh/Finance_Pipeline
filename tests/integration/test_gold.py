"""Gold after a complete run: the expected results that were worked out by hand for the made-up loans."""

from typing import Any

import pytest

from crp.common.context import Context
from crp.gold.grains import DIMENSIONS, ECONOMY, LOAN_FACTS, MEASURES
from stored import wrong_examples

# Rule of the examples -> the test cases of the Technical Design that they prove.
RULES = {
    "BRL-01, 11, 16": (14, 24),
    "BRL-03": (15, 28),
    "BRL-03, 04": (3, 15, 28),
    "BRL-04": (28,),
    "BRL-05, 10, 15": (2, 17),
    "BRL-08": (17,),
    "BRL-10": (26,),
    "BRL-12": (24, 27),
    "BRL-13": (25,),
    "BRL-14": (16,),
    "BRL-16": (29, 30),
    "BRL-17": (23,),
    "BRL-18": (36,),
    "O2": (2,),
    "T-16": (18,),
    "T-17": (18,),
}


# The columns that the report reads (Technical Design §6.3, build specification §9.3). They are written out here, so
# that nobody renames a column or changes a type by mistake.
RESULT = {
    "measure": "string",
    "measure_type": "string",
    "numerator": "decimal(18,2)",
    "denominator": "decimal(18,2)",
    "loans_behind": "int",
    "value": "decimal(18,6)",
    "low_observations": "boolean",
}
ORIGIN = {"run_id": "string", "release": "string", "data_cut_off": "date"}
GRAINS = {
    "delinquency_month": {"vintage": "int", "month_key": "date"},
    "default_curve": {"vintage": "int", "segment_key": "int", "loan_age": "int"},
    "loss_segment": {"vintage": "int", "segment_key": "int", "loss_type": "string"},
    "exit": {"vintage": "int", "exit_code": "string"},
    "default_outcome": {"vintage": "int", "default_year": "int", "outcome": "string"},
    "forbearance_year": {"vintage": "int", "year": "int", "forbearance_group": "string"},
    "state_month": {"state_key": "string", "month_key": "date"},
}
CURVE = {
    "age_complete": "boolean",
    "loans_below_age": "int",
    "late_entry_loans": "int",
    "unresolved_defaults": "int",
}
FACT_DEFAULT = {
    "loan_key": "bigint",
    "vintage": "int",
    "default_month": "date",
    "default_year": "int",
    "default_loan_age": "int",
    "forbearance_group": "string",
    "outcome": "string",
    "led_to_loss": "boolean",
    "run_id": "string",
}


@pytest.mark.parametrize("name", GRAINS)
def test_the_measures_have_the_documented_columns(built: Context, name: str) -> None:
    wanted = GRAINS[name] | RESULT | ORIGIN | (CURVE if name == "default_curve" else {})
    private, public = (built.tables.read(f"gold.{version}_{name}") for version in ("agg", "pub"))
    assert dict(private.dtypes) == wanted
    assert dict(public.dtypes) == wanted | {"is_hidden": "boolean"}
    # One row for each group and measure.
    assert private.count() == private.select(*GRAINS[name], "measure").distinct().count() > 0


def test_the_defaults_have_the_documented_columns(built: Context) -> None:
    assert dict(built.tables.read("gold.fact_default").dtypes) == FACT_DEFAULT


def gold_examples(expected: dict[str, Any]) -> list[dict[str, Any]]:
    return [example for example in expected["examples"] if example["table"].startswith("gold.")]


@pytest.mark.parametrize(
    "rule", [pytest.param(rule, marks=[pytest.mark.tc(number) for number in cases]) for rule, cases in RULES.items()]
)
def test_the_examples_of_each_rule(built: Context, expected: dict[str, Any], rule: str) -> None:
    examples = [example for example in gold_examples(expected) if example["rule"] == rule]
    assert examples
    assert wrong_examples(built, examples) == []


def test_no_example_is_left_out(expected: dict[str, Any]) -> None:
    assert {example["rule"] for example in gold_examples(expected)} == RULES.keys()


@pytest.mark.tc(20)
def test_every_result_carries_its_run_and_release(built: Context) -> None:
    for table in MEASURES:
        origins = built.tables.read(f"gold.{table}").select("run_id", "release", "data_cut_off").distinct().collect()
        assert [tuple(row) for row in origins] == [("built-1", "48", built.settings.data_cut_off)], table


def test_money_and_rates_are_exact_numbers(built: Context) -> None:
    """A floating point number would make two runs differ in the last digits."""
    for table in (*DIMENSIONS, *LOAN_FACTS, *ECONOMY, *MEASURES):
        types = dict(built.tables.read(f"gold.{table}").dtypes)
        assert not {"double", "float"} & set(types.values()), table
        if table in MEASURES:
            wanted = {"numerator": "decimal(18,2)", "denominator": "decimal(18,2)", "value": "decimal(18,6)"}
            assert wanted.items() <= types.items(), table


@pytest.mark.tc(18)
def test_a_state_without_unemployment_data_keeps_its_loans(built: Context) -> None:
    """Puerto Rico has no series and October 2025 was never published. Both stay in the table, with an empty rate."""
    rows = built.tables.read("gold.agg_state_month").where("state_key = 'PR' OR month_key = '2025-10-01'").collect()
    loans = [row["value"] for row in rows if row["measure"] == "active_loans"]
    rates = [row["value"] for row in rows if row["measure"] == "unemployment_rate"]
    assert loans
    assert min(loans) > 0
    assert set(rates) == {None}
