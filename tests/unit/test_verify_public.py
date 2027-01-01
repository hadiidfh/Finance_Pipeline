"""Checks 5 and 7 on small tables: examples are compared exactly, and every way to work out a hidden value is found."""

from datetime import date
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from crp.verify.check_public import check_export, compare_public
from crp.verify.check_rules import differences_of, is_same
from crp.verify.outcome import Status
from crp.verify.public_relations import GRAINS, Cell, Facts, derivable, leaks_of, without_early_months

pytestmark = pytest.mark.tc(36)

MONTH = date(2020, 5, 1)
EXAMPLE = {
    "rule": "BRL-01",
    "what": "a default",
    "table": "gold.fact_default",
    "where": {"loan_id": "F07Q19900001"},
    "expect": {"default_age": 7},
}


@pytest.mark.parametrize(
    ("expected", "found", "same"),
    [
        ("0.071795", Decimal("0.071795"), True),
        ("0.071795", Decimal("0.071796"), False),
        (3, 3, True),
        (None, 0, False),
        (True, 1, False),
        ("2020-05-01", MONTH, True),
        ("main", "main", True),
        ("main", 1, False),
    ],
)
def test_values_are_compared_exactly(expected, found, same):
    assert is_same(expected, found) is same


def test_an_example_needs_exactly_one_row_with_the_value():
    keys = {"F07Q19900001": 5}
    good = {"loan_key": 5, "default_age": 7}
    assert differences_of(EXAMPLE, [good, {"loan_key": 6, "default_age": 1}], keys) == []
    assert "expected 7" in differences_of(EXAMPLE, [good | {"default_age": 8}], keys)[0]
    assert "0 rows, expected 1" in differences_of(EXAMPLE, [], keys)[0]
    assert "2 rows, expected 1" in differences_of(EXAMPLE, [good, good], keys)[0]
    assert "no column default_age" in differences_of(EXAMPLE, [{"loan_key": 5}], keys)[0]
    unknown = differences_of(EXAMPLE, [good], {})[0]
    assert "not in gold.dim_loan" in unknown
    assert "F07Q1" not in unknown


def _states(*numbers, total_hidden=False):
    """One month of 30+ rates: (late loans, loans, hidden) per state, and their sum as one vintage."""
    cells = {
        Cell("state_month", (state, MONTH), "rate_30_plus_loans"): Facts(Decimal(late), loans, hidden)
        for state, (late, loans, hidden) in enumerate(numbers)
    }
    late, loans = sum(row[0] for row in numbers), sum(row[1] for row in numbers)
    total = Cell("delinquency_month", (2020, MONTH), "rate_30_plus_loans")
    return cells | {total: Facts(Decimal(late), loans, total_hidden)}


@pytest.mark.parametrize(
    ("cells", "reason"),
    [
        (_states((3, 9, True), (5, 50, False)), "follows from the shown values"),
        (_states((1, 4, True), (1, 4, True), (5, 50, False)), "fewer than 10 loans together"),
        (_states((0, 9, True), (0, 12, True), (5, 50, False)), "only one value is possible"),
        (_states((9, 9, True), (12, 12, True), (5, 50, False)), "only one value is possible"),
    ],
)
def test_a_hidden_state_that_can_be_worked_out_is_found(cells, reason):
    assert any(reason in leak for leak in leaks_of(cells))


def test_two_hidden_states_with_enough_loans_are_safe():
    assert list(leaks_of(_states((3, 9, True), (2, 12, True), (5, 50, False)))) == []


def test_one_hidden_state_is_safe_if_the_total_is_hidden():
    assert list(leaks_of(_states((3, 9, True), (5, 50, False), total_hidden=True))) == []


def test_a_hidden_90_day_rate_is_known_if_nobody_is_30_days_late():
    cells = _states((0, 9, False), (5, 50, False))
    cells[Cell("state_month", (0, MONTH), "rate_90_plus_loans")] = Facts(Decimal(0), 9, True)
    assert any("must be 0" in leak for leak in leaks_of(cells))


def _curve(*groups, total_hidden=False):
    """The last age of one vintage: (defaults, loans, hidden, credit exits) per group."""
    cells, defaults, loans = {}, 0, 0
    for segment, (numerator, behind, hidden, exits) in enumerate(groups, start=1):
        cells[Cell("default_curve", (2007, segment, 40), "rate")] = Facts(Decimal(numerator), behind, hidden)
        cells[Cell("loss_segment", (2007, segment, "main"), "loans_with_loss")] = Facts(Decimal(exits), exits, False)
        defaults, loans = defaults + numerator, loans + behind
    return cells | {Cell("default_curve", (2007, 0, 40), "rate"): Facts(Decimal(defaults), loans, total_hidden)}


def test_hiding_the_total_does_not_help_at_the_last_age():
    cells = _curve((2, 9, True, 0), (6, 50, False, 0), total_hidden=True)
    assert any("follows from the shown values" in leak for leak in leaks_of(cells))


def test_credit_exits_are_a_known_minimum_of_the_defaults():
    assert any("only one value" in leak for leak in leaks_of(_curve((2, 9, True, 2), (3, 12, True, 3))))
    assert list(leaks_of(_curve((2, 9, True, 1), (3, 12, True, 2)))) == []


def test_the_losses_of_segments_and_of_default_years_share_one_total():
    def loss(table, grain, measure, amount, hidden=False):
        return {Cell(table, grain, measure): Facts(Decimal(amount), 20, hidden)}

    cells = loss("loss_segment", (2007, 0, "main"), "total_loss", 300, hidden=True)
    cells |= loss("loss_segment", (2007, 1, "main"), "total_loss", 100, hidden=True)
    cells |= loss("loss_segment", (2007, 2, "main"), "total_loss", 200)
    assert list(leaks_of(cells)) == []
    cells |= loss("forbearance_year", (2007, 2009, "never"), "net_loss", 300)
    leaks = list(leaks_of(cells))
    assert len(leaks) == 2  # the total follows from the years, and then the segment from the total


def test_the_function_of_appendix_c_solves_several_equations_together():
    # a + b = known, b + c = known, a - c = known gives nothing; adding a + c = known gives everything.
    equations = [{"a": 1, "b": 1}, {"b": 1, "c": 1}, {"a": 1, "c": -1}]
    assert derivable(equations, {"a", "b", "c"}) == set()
    assert derivable([*equations, {"a": 1, "c": 1}], {"a", "b", "c"}) == {"a", "b", "c"}


def _row(name, grain, measure, kind, loans, value):
    values = {"numerator": Decimal(loans), "denominator": Decimal(100), "loans_behind": loans, "value": value}
    return dict(zip(GRAINS[name], grain, strict=True)) | {"measure": measure, "measure_type": kind} | values


HIDDEN = {"numerator": None, "denominator": None, "loans_behind": None, "value": None, "is_hidden": True}


def _compare(private, public):
    empty = {name: [] for name in GRAINS}
    return compare_public(empty | {"loss_segment": private}, empty | {"loss_segment": public})


def test_nine_loans_are_hidden_and_ten_are_shown():
    nine, ten = (_row("loss_segment", (2007, loans, "main"), "severity", "severity", loans, 1) for loans in (9, 10))
    shown = {"is_hidden": False}
    assert _compare([nine, ten], [nine | HIDDEN, ten | shown]).status is Status.PASS
    assert "fewer than 10 loans" in _compare([nine], [nine | shown]).differences[0]
    assert "not empty" in _compare([nine], [nine | {"is_hidden": True}]).differences[0]
    assert "differs" in _compare([ten], [ten | shown | {"value": 2}]).differences[0]
    assert any("missing" in text for text in _compare([ten], []).differences)


def test_the_public_version_starts_with_the_first_month_of_ten_loans():
    def months(*loans):
        return [
            _row("state_month", (state, date(2007, number, 1)), "active_loans", "count", active, active)
            for number, states in enumerate(loans, start=1)
            for state, active in zip(("CA", "TX"), states, strict=True)
        ]

    def part_of(private, public):
        empty = {name: [] for name in GRAINS}
        shown = [row | {"is_hidden": False} for row in public]
        return compare_public(without_early_months(empty | {"state_month": private}), empty | {"state_month": shown})

    rows = months((5, 4), (5, 5), (3, 1))  # 9, 10 and 4 loans
    assert part_of(rows, rows[2:]).status is Status.PASS
    assert "6 rows, the private table has 4" in part_of(rows, rows).differences[0]
    assert any("missing" in text for text in part_of(rows, rows[4:]).differences)


def test_a_count_is_never_hidden():
    count = _row("loss_segment", (2007, 1, "main"), "loans_with_loss", "count", 3, 3)
    assert "a count" in _compare([count], [count | HIDDEN]).differences[0]


@pytest.mark.parametrize(("late", "passes"), [(9, False), (10, True), (91, False), (90, True)])
def test_a_balance_rate_never_separates_fewer_than_ten_loans(late, passes):
    def row(measure, loans):
        return _row("delinquency_month", (2007, MONTH), measure, "rate", 100, Decimal("0.1")) | {"numerator": loans}

    rates = {"rate_30_plus_loans": late, "rate_90_plus_loans": 0}
    balances = {"rate_30_plus_balance": 5000, "rate_90_plus_balance": 0}
    private = [row(measure, number) for measure, number in (rates | balances).items()]
    no_dollars = {"numerator": None, "denominator": None}
    public = [row | (no_dollars if row["measure"] in balances else {}) | {"is_hidden": False} for row in private]
    empty = {name: [] for name in GRAINS}
    part = compare_public(empty | {"delinquency_month": private}, empty | {"delinquency_month": public})
    assert (part.status is Status.PASS) is passes


def test_the_public_export_holds_public_tables_without_loans(tmp_path):
    def write(name, **columns):
        path = tmp_path / "public" / name / "part-1.parquet"
        path.parent.mkdir(parents=True)
        pq.write_table(pa.table(columns), path)

    write("pub_exit", vintage=[2007], loans=[5])
    assert check_export(tmp_path).status is Status.PASS
    write("dim_loan", loan_id=["F07Q19900001"])
    problems = check_export(tmp_path).differences
    assert len(problems) == 3
    assert not any("F07Q1" in text for text in problems)
    assert check_export(tmp_path / "empty").status is Status.FAIL
