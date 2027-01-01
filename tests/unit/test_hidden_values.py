"""BRL-18: which values the public version hides."""

import random
from datetime import date

import pytest
from made_up_rows import (
    LIMIT,
    MONTH,
    Shape,
    aggregate,
    count,
    curve,
    loss_cell,
    net_loss,
    publish,
    random_loans,
    state,
    vintage_month,
)

from crp.export.agg_rows import AggRow, RowId
from crp.export.hidden_values import choose_hidden, without_early_months
from crp.export.public_proof import prove_public

pytestmark = pytest.mark.tc(36)

LATE_30, LATE_90 = "rate_30_plus_loans", "rate_90_plus_loans"
BALANCE_30, BALANCE_90 = "rate_30_plus_balance", "rate_90_plus_balance"


def hidden_curve(rows: list[AggRow]) -> dict[int, list[int]]:
    """Segment -> hidden ages."""
    result: dict[int, list[int]] = {}
    for row_id in sorted(choose_hidden(rows, LIMIT)):
        if row_id.table == "agg_default_curve":
            result.setdefault(row_id.grain[1], []).append(row_id.grain[2])
    return result


def hidden_month(rows: list[AggRow]) -> dict[object, set[str]]:
    """State or vintage -> hidden loan rates."""
    result: dict[object, set[str]] = {}
    for row_id in choose_hidden(rows, LIMIT):
        if row_id.measure in (LATE_30, LATE_90):
            result.setdefault(row_id.grain[0], set()).add(row_id.measure)
    return result


def hidden_losses(rows: list[AggRow]) -> set[tuple]:
    return {row_id.grain[1:] for row_id in choose_hidden(rows, LIMIT) if row_id.measure in ("total_loss", "net_loss")}


def assert_proven(rows: list[AggRow]) -> None:
    assert prove_public(rows, publish(rows, choose_hidden(rows, LIMIT)), LIMIT) == []


# --- The first months ---


@pytest.mark.parametrize(
    ("loans", "public_months"),
    [
        ({2007: [9, 10, 12]}, {2, 3}),
        ({2007: [6, 12], 2015: [4, 0]}, {1, 2}),  # all vintages together
        ({2007: [3, 12, 8, 20]}, {2, 3, 4}),  # a small month later on stays, with its rates hidden
        ({2007: [3, 9]}, set()),
    ],
)
def test_the_months_start_when_10_loans_are_active(loans: dict[int, list[int]], public_months: set[int]) -> None:
    rows = [count("agg_exit", (2007, "01"), "loans", 3)]
    for vintage, numbers in loans.items():
        for number, active in enumerate(numbers, start=1):
            rows.append(count("agg_delinquency_month", (vintage, date(2007, number, 1)), "active_loans", active))
            rows.append(count("agg_state_month", ("TX", date(2007, number, 1)), "active_loans", active))
    shared = without_early_months(rows, LIMIT)
    for table in ("agg_delinquency_month", "agg_state_month"):
        assert {row.grain[1].month for row in shared if row.table == table} == public_months
    assert rows[0] in shared


# --- Rule 1 to 3 ---


@pytest.mark.parametrize(("loans", "is_hidden"), [(0, False), (1, True), (9, True), (10, False)])
@pytest.mark.parametrize("measure", ["total_loss", "average_loss", "severity"])
def test_loss_values_are_hidden_from_1_to_9_loans(loans: int, is_hidden: bool, measure: str) -> None:
    hidden = choose_hidden(loss_cell(2007, 0, "main", 100 * loans, loans), LIMIT)
    assert (RowId("agg_loss_segment", (2007, 0, "main"), measure) in hidden) == is_hidden


@pytest.mark.parametrize(("loans", "is_hidden"), [(0, False), (1, True), (9, True), (10, False)])
def test_rates_and_balances_are_hidden_from_1_to_9_loans(loans: int, is_hidden: bool) -> None:
    hidden = choose_hidden(vintage_month(2015, loans, 0, 0), LIMIT)
    for measure in (LATE_30, LATE_90, BALANCE_30, BALANCE_90, "active_balance"):
        assert (RowId("agg_delinquency_month", (2015, MONTH), measure) in hidden) == is_hidden


def test_counts_and_economic_values_are_never_hidden() -> None:
    rate = AggRow("agg_state_month", ("GU", MONTH), "mortgage_rate", "economic", None, None, 1, None)
    assert choose_hidden([rate, count("agg_exit", (2020, "03"), "loans", 1)], LIMIT) == set()


# --- Curve ---


def test_curve_hides_the_next_smallest_group_at_all_ages() -> None:
    rows = curve(2015, {1: (9, [1, 2]), 2: (50, [1, 4]), 3: (40, [2, 3])})
    assert hidden_curve(rows) == {1: [0, 1], 3: [0, 1]}
    assert_proven(rows)


def test_curve_adds_groups_until_10_loans_are_together() -> None:
    rows = curve(2015, {1: (2, [1, 1]), 2: (2, [1, 1]), 3: (40, [1, 3]), 4: (50, [2, 3])})
    assert hidden_curve(rows) == {1: [0, 1], 2: [0, 1], 3: [0, 1]}
    assert_proven(rows)


def test_curve_hides_all_at_ages_where_the_hidden_rest_is_0() -> None:
    rows = curve(2015, {1: (9, [0, 0, 1]), 2: (50, [3, 4, 5]), 3: (40, [0, 0, 3])})
    assert hidden_curve(rows) == {0: [0, 1], 1: [0, 1, 2], 3: [0, 1, 2]}
    assert_proven(rows)


def test_curve_adds_a_group_when_the_hidden_rest_is_everybody() -> None:
    rows = curve(2015, {1: (4, [4]), 2: (8, [8]), 3: (40, [7]), 4: (50, [6])})
    assert hidden_curve(rows) == {1: [0], 2: [0], 3: [0]}
    assert_proven(rows)


def test_curve_uses_credit_exits_as_the_minimum_at_the_last_age() -> None:
    groups = {1: (9, [1, 2]), 2: (20, [1, 3]), 3: (40, [2, 7])}
    assert hidden_curve(curve(2015, groups)) == {1: [0, 1], 2: [0, 1]}
    exits = [*loss_cell(2015, 1, "main", 0, 0, no_loss=2), *loss_cell(2015, 2, "main", 0, 0, no_loss=3)]
    rows = [*curve(2015, groups), *exits]
    assert hidden_curve(rows) == {1: [0, 1], 2: [0, 1], 3: [0, 1]}
    assert_proven(rows)


def test_curve_uses_sold_loans_when_all_of_them_defaulted() -> None:
    """Two sold loans in the vintage and two sold defaults: each sold loan is a known default of its group."""
    groups = {1: (9, [2]), 2: (20, [1]), 3: (40, [7])}
    sold = [
        *loss_cell(2015, 1, "code 15", 500, 2),
        count("agg_exit", (2015, "15"), "loans", 2),
        count("agg_default_outcome", (2015, 2015, "sold (code 15)"), "defaults", 2),
        count("agg_default_outcome", (2015, 2015, "recovered and still active"), "defaults", 8),
        *loss_cell(2015, 2, "main", 0, 0, no_loss=1),
    ]
    rows = [item for item in curve(2015, groups) if item.table != "agg_default_outcome"] + sold
    assert hidden_curve(rows) == {1: [0], 2: [0], 3: [0]}
    assert_proven(rows)


# --- States against vintages ---


def test_month_hides_both_rates_of_the_next_smallest_state() -> None:
    rows = [*state("GU", 9, 2, 1), *state("CA", 50, 6, 3), *state("TX", 40, 5, 2), *vintage_month(2015, 99, 13, 6)]
    assert hidden_month(rows) == {"GU": {LATE_30, LATE_90}, "TX": {LATE_30, LATE_90}}


def test_month_adds_states_until_somebody_is_late() -> None:
    rows = [*state("GU", 9, 0, 0), *state("PR", 20, 0, 0), *state("TX", 60, 12, 11), *vintage_month(2015, 89, 12, 11)]
    assert set(hidden_month(rows)) == {"GU", "PR", "TX"}
    assert_proven(rows)


def test_month_with_nobody_late_hides_the_smallest_vintage() -> None:
    late = [*vintage_month(2007, 40, 0, 0), *vintage_month(2015, 49, 0, 0)]
    rows = [*state("GU", 9, 0, 0), *state("CA", 80, 0, 0), *late]
    assert hidden_month(rows) == {key: {LATE_30, LATE_90} for key in ("GU", 2007)}
    assert_proven(rows)


def test_month_with_nobody_90_days_late_hides_a_vintage_that_has_late_loans() -> None:
    late = [*vintage_month(2007, 40, 0, 0), *vintage_month(2015, 49, 12, 0)]
    rows = [*state("GU", 9, 1, 0), *state("CA", 80, 11, 0), *late]
    assert hidden_month(rows) == {"GU": {LATE_30, LATE_90}, "CA": {LATE_30, LATE_90}, 2015: {LATE_90}}
    assert_proven(rows)


def test_month_does_not_rely_on_a_vintage_without_defaults() -> None:
    """The default counts show that nobody of 2007 can be 90 days late yet, so hiding its rate would not help."""
    late = [*vintage_month(2007, 40, 11, 0, defaults=0), *vintage_month(2015, 49, 12, 0)]
    rows = [*state("GU", 9, 1, 0), *state("CA", 80, 22, 0), *late]
    assert hidden_month(rows)[2015] == {LATE_90}
    assert 2007 not in hidden_month(rows)
    assert_proven(rows)


def test_small_vintage_needs_a_hidden_state() -> None:
    late = [*vintage_month(2007, 89, 20, 10), *vintage_month(2015, 5, 1, 1)]
    rows = [*state("TX", 14, 3, 1), *state("CA", 80, 18, 10), *late]
    assert hidden_month(rows) == {"TX": {LATE_30, LATE_90}, 2015: {LATE_30, LATE_90}}
    assert_proven(rows)


# --- Losses ---


def test_loss_segments_hide_the_next_smallest_cell_as_a_whole() -> None:
    cells = {1: (300, 9), 2: (900, 30), 3: (500, 20)}
    for loss_type in ("main", "code 15"):
        rows = loss_cell(2007, 0, loss_type, 1700, 59)
        for segment, (loss, loans) in cells.items():
            rows += loss_cell(2007, segment, loss_type, loss, loans)
        assert hidden_losses(rows) == {(1, loss_type), (3, loss_type)}
        hidden = choose_hidden(rows, LIMIT)
        assert len(hidden) == (6 if loss_type == "main" else 2)


def test_net_losses_by_year_add_up_to_the_main_loss() -> None:
    rows = [
        *loss_cell(2007, 0, "main", 1700, 59),
        *loss_cell(2007, 1, "main", 1700, 59),
        net_loss(2007, 2009, "not available", 1500, 40),
        net_loss(2007, 2010, "not available", 500, 15),
        net_loss(2007, 2015, "outside forbearance", -300, 4),
    ]
    assert hidden_losses(rows) == {(2010, "not available"), (2015, "outside forbearance")}
    assert_proven(rows)


def test_two_hidden_losses_with_4_loans_together_need_a_third() -> None:
    rows = loss_cell(2007, 0, "main", 100, 64)
    for segment, loans in ((1, 2), (2, 2), (3, 25), (4, 35), (5, 0)):
        rows += loss_cell(2007, segment, "main", 100 if segment == 1 else 0, loans)
    assert hidden_losses(rows) == {(1, "main"), (2, "main"), (3, "main")}


def test_hidden_total_needs_no_more_hidden_parts() -> None:
    rows = [*loss_cell(2020, 0, "main", 900, 9), *loss_cell(2020, 1, "main", 900, 9), *loss_cell(2020, 2, "main", 0, 0)]
    assert hidden_losses(rows) == {(0, "main"), (1, "main")}


# --- Balance rates ---


@pytest.mark.parametrize(
    ("late_90", "days_30_to_89", "current", "shown"),
    [
        (10, 10, 10, {BALANCE_30, BALANCE_90}),
        (0, 10, 10, {BALANCE_30, BALANCE_90}),
        (0, 0, 10, {BALANCE_30, BALANCE_90}),
        (9, 10, 10, {BALANCE_30}),
        (10, 9, 10, {BALANCE_30}),
        (10, 10, 9, {BALANCE_90}),
        (9, 10, 9, set()),
        (0, 9, 10, {BALANCE_90}),
        (5, 4, 10, set()),
    ],
)
def test_balance_rates_never_separate_1_to_9_loans(
    late_90: int, days_30_to_89: int, current: int, shown: set[str]
) -> None:
    late_30 = late_90 + days_30_to_89
    rows = vintage_month(2015, late_30 + current, late_30, late_90)
    hidden = {row_id.measure for row_id in choose_hidden(rows, LIMIT)}
    assert {BALANCE_30, BALANCE_90} - hidden == shown


def test_balance_rate_is_hidden_with_its_loan_rate() -> None:
    rows = [*state("GU", 9, 0, 0), *state("CA", 80, 0, 0), *vintage_month(2015, 89, 0, 0)]
    hidden = {row_id.measure for row_id in choose_hidden(rows, LIMIT) if row_id.grain[0] == 2015}
    assert hidden == {LATE_30, LATE_90, BALANCE_30, BALANCE_90}


# --- General ---


def test_order_of_the_rows_does_not_matter() -> None:
    rng = random.Random(9900000)
    for _ in range(50):
        rows = aggregate(random_loans(rng, Shape(2, 4, 4, 5, (12, 60), 0.4)))
        expected = choose_hidden(rows, LIMIT)
        rng.shuffle(rows)
        assert choose_hidden(rows, LIMIT) == expected
