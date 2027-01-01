"""AC-36: no hidden value can be worked out from the public version, and the proof notices when one can."""

import random
from collections import defaultdict
from collections.abc import Iterator
from datetime import date
from itertools import product

import pytest
from made_up_rows import (
    LIMIT,
    MONTH,
    Shape,
    aggregate,
    count,
    curve,
    in_month,
    loss_cell,
    net_loss,
    publish,
    random_loans,
    real_size_rows,
    state,
    vintage_month,
)

from crp.export.agg_rows import AggRow, RowId
from crp.export.hidden_values import choose_hidden, without_early_months
from crp.export.public_proof import prove_public

pytestmark = pytest.mark.tc(36)

CURVE, STATE, DELINQUENCY = "agg_default_curve", "agg_state_month", "agg_delinquency_month"
RATE = "cumulative_default_rate"
LATE = ("rate_30_plus_loans", "rate_90_plus_loans")
OUTCOME = "recovered and still active"
SMALL_WORLD = Shape(vintages=2, segments=3, states=3, months=4, loans=(6, 25), late=0.45)
MIXED_WORLD = Shape(vintages=2, segments=4, states=5, months=6, loans=(20, 70), late=0.45)


def prove(rows: list[AggRow], hidden: set[RowId], min_loans: int = LIMIT) -> list[str]:
    return prove_public(rows, publish(without_early_months(rows, min_loans), hidden), min_loans)


def curve_cells(vintage: int, segments: list[int], ages: list[int]) -> set[RowId]:
    return {RowId(CURVE, (vintage, segment, age), RATE) for segment in segments for age in ages}


def month_cells(table: str, key: object, rates: tuple[str, ...] = LATE) -> set[RowId]:
    return {RowId(table, (key, MONTH), rate) for rate in rates}


# --- The public rows are the private rows ---


def loss_example() -> tuple[list[AggRow], set[RowId]]:
    rows = loss_cell(2007, 0, "main", 1700, 59)
    for segment, loss, loans in ((1, 300, 9), (2, 900, 30), (3, 500, 20)):
        rows += loss_cell(2007, segment, "main", loss, loans)
    rows += [
        net_loss(2007, 2009, "not available", 1500, 40),
        net_loss(2007, 2010, "not available", 500, 15),
        net_loss(2007, 2015, "outside forbearance", -300, 4),
    ]
    return rows, choose_hidden(rows, LIMIT)


def test_a_missing_an_added_and_a_double_row_are_found() -> None:
    rows, hidden = loss_example()
    public = publish(rows, hidden)
    assert prove_public(rows, public, LIMIT) == []
    assert "missing" in prove_public(rows, public[1:], LIMIT)[0]
    assert "not in the private" in prove_public(rows[1:], public, LIMIT)[0]
    assert "2 times" in prove_public(rows, [*public, public[0]], LIMIT)[0]


def test_a_hidden_row_with_content_and_a_changed_shown_row_are_found() -> None:
    rows, hidden = loss_example()
    public = publish(rows, hidden)
    for index, item in enumerate(public):
        wrong = item._replace(loans_behind=3) if item.is_hidden else item._replace(value=None)
        assert prove_public(rows, [*public[:index], wrong, *public[index + 1 :]], LIMIT)


def test_a_balance_rate_with_dollars_is_found() -> None:
    rows = vintage_month(2015, 30, 20, 10)
    public = [item._replace(numerator=rows[4].numerator) if item.measure == rows[4].measure else item for item in rows]
    assert any("numerator" in finding for finding in prove_public(rows, public, LIMIT))


def test_a_hidden_count_is_found() -> None:
    rows = [count("agg_exit", (2020, "03"), "loans", 3)]
    assert "must be shown" in prove(rows, {rows[0].row_id})[0]


def test_findings_hold_no_loss_value() -> None:
    rows, _ = loss_example()
    text = " ".join(prove(rows, set()))
    assert text
    assert not any(value in text for value in ("300", "1700", "900", "500", "1500"))


# --- Shown again: each value that was hidden is needed ---


def curve_example() -> list[AggRow]:
    return curve(2015, {1: (9, [0, 0, 1]), 2: (50, [3, 4, 5]), 3: (40, [0, 0, 3])})


def month_example() -> list[AggRow]:
    vintages = [*vintage_month(2007, 40, 0, 0), *vintage_month(2015, 49, 12, 0)]
    return [*state("GU", 9, 1, 0), *state("CA", 80, 11, 0), *vintages]


def small_vintage_example() -> list[AggRow]:
    vintages = [*vintage_month(2007, 89, 20, 10), *vintage_month(2015, 5, 1, 1)]
    return [*state("TX", 14, 3, 1), *state("CA", 80, 18, 10), *vintages]


def balance_example() -> list[AggRow]:
    return vintage_month(2015, 28, 18, 9)


@pytest.mark.parametrize(
    "rows",
    [curve_example(), month_example(), small_vintage_example(), loss_example()[0], balance_example()],
    ids=["curve", "month without 90+", "small vintage", "losses", "balance rates"],
)
def test_every_planted_leak_is_found(rows: list[AggRow]) -> None:
    hidden = choose_hidden(rows, LIMIT)
    assert hidden
    assert prove(rows, hidden) == []
    for shown_again in hidden:
        assert prove(rows, hidden - {shown_again}), f"not found: {shown_again}"


def test_hidden_rest_of_0_is_found() -> None:
    rows = curve_example()
    hidden = curve_cells(2015, [1, 3], [0, 1, 2])
    assert len(prove(rows, hidden)) == 4


def test_hidden_rest_of_everybody_is_found() -> None:
    rows = curve(2015, {1: (4, [4]), 2: (8, [8]), 3: (40, [7])})
    assert len(prove(rows, curve_cells(2015, [1, 2], [0]))) == 2


def test_hidden_rest_of_4_loans_is_found() -> None:
    rows = curve(2015, {1: (2, [1]), 2: (2, [1]), 3: (40, [7])})
    findings = prove(rows, curve_cells(2015, [1, 2], [0]))
    assert len(findings) == 1
    assert "2 cell(s) with 4 loans" in findings[0]


def test_minimum_from_credit_exits_is_found() -> None:
    rows = curve(2015, {1: (9, [2]), 2: (20, [3]), 3: (40, [7])})
    hidden = curve_cells(2015, [1, 2], [0])
    assert prove(rows, hidden) == []
    rows += [*loss_cell(2015, 1, "main", 0, 0, no_loss=2), *loss_cell(2015, 2, "main", 0, 0, no_loss=3)]
    assert len(prove(rows, hidden)) == 2


def test_hiding_all_at_the_last_age_does_not_help() -> None:
    rows = curve(2015, {1: (9, [0]), 2: (20, [0]), 3: (40, [7])})
    findings = prove(rows, curve_cells(2015, [0, 1, 2], [0]))
    assert len(findings) == 3


def test_a_group_hidden_at_some_ages_is_found() -> None:
    rows = curve(2015, {1: (20, [1, 2, 3]), 2: (30, [1, 2, 3]), 3: (40, [7, 8, 9])})
    assert prove(rows, curve_cells(2015, [1, 2], [0, 1, 2])) == []
    assert any("some ages" in finding for finding in prove(rows, curve_cells(2015, [1, 2], [1, 2])))


def test_vintage_without_any_default_is_reported() -> None:
    rows = curve(2015, {1: (9, [0]), 2: (20, [0])})
    assert prove(rows, choose_hidden(rows, LIMIT))


def test_month_in_a_year_without_any_default_is_reported() -> None:
    rows = [*state("GU", 9, 3, 0), *state("CA", 80, 11, 0), *vintage_month(2015, 89, 14, 0, defaults=0)]
    findings = prove(rows, choose_hidden(rows, LIMIT))
    assert findings
    assert all("rate_90_plus_loans" in finding for finding in findings)


def first_months(loans: int) -> list[AggRow]:
    """A vintage that starts in December 2014 with a few loans. Its first default is in 2015."""
    first = [*state("CA", loans - 2, 0, 0), *state("TX", 2, 0, 0), *vintage_month(2015, loans, 0, 0)]
    later = [*state("CA", 80, 11, 4), *state("TX", 30, 5, 2), *vintage_month(2015, 110, 16, 6)]
    return [*in_month(first, date(2014, 12, 1)), *later]


def test_a_first_month_with_9_loans_must_be_left_out() -> None:
    rows = first_months(9)
    hidden = choose_hidden(rows, LIMIT)
    assert prove(rows, hidden) == []
    shown = prove_public(rows, publish(rows, hidden), LIMIT)
    assert len(shown) == len([row for row in rows if row.grain[1] == date(2014, 12, 1)])
    assert all("2014-12-01" in finding and "fewer than 10 loans" in finding for finding in shown)


def test_a_first_month_with_10_loans_must_not_be_left_out() -> None:
    rows = first_months(10)
    later = [row for row in rows if row.grain[1] != date(2014, 12, 1)]
    findings = prove_public(rows, publish(later, choose_hidden(later, LIMIT)), LIMIT)
    assert len(findings) == len(rows) - len(later)
    assert all("is missing in the public version" in finding for finding in findings)


def test_tables_that_disagree_are_reported() -> None:
    rows = [*state("GU", 20, 3, 0), *state("CA", 80, 11, 0), *vintage_month(2015, 100, 15, 0)]
    assert "do not add up" in prove(rows, set())[0]


# --- Random tables ---


def everything_hidden(rows: list[AggRow]) -> set[RowId]:
    return {item.row_id for item in rows if item.measure_type not in ("count", "economic")}


def places(findings: list[str]) -> set[str]:
    """The sum that each finding belongs to: a month for the delinquency rates, a vintage for the curve."""
    result = set()
    for finding in findings:
        table, grain = finding.split(")")[0].split(" (")
        parts = grain.split(", ")
        result.add(f"month {parts[1]}" if table in (STATE, DELINQUENCY) else f"{table} {parts[0]}")
    return result


@pytest.mark.parametrize(
    ("shape", "min_loans", "seeds", "at_least_proven"),
    [(SMALL_WORLD, 3, 1000, 250), (MIXED_WORLD, LIMIT, 2300, 2000)],
    ids=["small", "mixed"],
)
def test_random_tables_are_proven_unless_nothing_could_help(
    shape: Shape, min_loans: int, seeds: int, at_least_proven: int
) -> None:
    """A finding is allowed only in a sum where even hiding every value would leave one."""
    proven = 0
    for seed in range(seeds):
        rows = aggregate(random_loans(random.Random(seed), shape))
        findings = prove(rows, choose_hidden(rows, min_loans), min_loans)
        proven += not findings
        if findings:
            cannot_help = places(prove(rows, everything_hidden(rows), min_loans))
            assert places(findings) <= cannot_help, f"seed {seed}: {findings}"
    print(f"{proven} of {seeds} random tables were proven, the others cannot be")
    assert proven >= at_least_proven


def test_tables_of_the_real_size_are_proven() -> None:
    rows = real_size_rows(random.Random(9900005))
    assert len(rows) > 70_000
    assert prove(rows, choose_hidden(rows, LIMIT)) == []


# --- Brute force: try every possible set of numbers ---


def certain_cells(worlds: Iterator[dict[RowId, int]]) -> set[RowId]:
    seen: dict[RowId, set[int]] = defaultdict(set)
    for world in worlds:
        for cell, number in world.items():
            seen[cell].add(number)
    return {cell for cell, numbers in seen.items() if len(numbers) == 1}


def proven_certain(rows: list[AggRow], hidden: set[RowId]) -> set[str]:
    """Cells that the proof can work out. A limit of 1 switches off the rules about small numbers of loans."""
    findings = [finding for finding in prove(rows, hidden, 1) if "work it out" in finding]
    return {finding.split(":")[0] for finding in findings}


def names(cells: set[RowId]) -> set[str]:
    return {f"{cell.table} ({', '.join(map(str, cell.grain))}) {cell.measure}" for cell in cells}


def month_worlds(rows: list[AggRow], hidden: set[RowId]) -> Iterator[dict[RowId, int]]:
    """Every way to fill the hidden loan rates of one month that fits all public values."""
    index = {item.row_id: item for item in rows}
    options = []
    for item in rows:
        if item.measure != LATE[0]:
            continue
        cells = [item.row_id, item.row_id._replace(measure=LATE[1])]
        loans, limit = item.loans_behind or 0, item.loans_behind or 0
        if item.table == DELINQUENCY:
            limit = int(index[RowId("agg_default_outcome", (item.grain[0], 2015, OUTCOME), "defaults")].numerator or 0)
        ranges = [range(loans + 1) if cell in hidden else [int(index[cell].numerator or 0)] for cell in cells]
        sign = 1 if item.table == STATE else -1
        fits = [(late_30, late_90) for late_30, late_90 in product(*ranges) if late_90 <= min(late_30, limit)]
        options.append((cells, sign, fits))
    for combination in product(*(fits for _, _, fits in options)):
        signed = [(sign * a, sign * b) for (_, sign, _), (a, b) in zip(options, combination, strict=True)]
        if sum(a for a, _ in signed) == 0 and sum(b for _, b in signed) == 0:
            world = {}
            for (cells, _, _), numbers in zip(options, combination, strict=True):
                world |= {cell: number for cell, number in zip(cells, numbers, strict=True) if cell in hidden}
            yield world


def random_month(rng: random.Random) -> list[AggRow]:
    loans = [
        (rng.choice(("AA", "BB", "CC")), rng.choice((2007, 2015)), rng.choice((0, 0, 1, 3)))
        for _ in range(rng.randint(2, 7))
    ]
    rows: list[AggRow] = []
    for place, build in ((0, state), (1, vintage_month)):
        for key in sorted({loan[place] for loan in loans}):
            days = [loan[2] for loan in loans if loan[place] == key]
            late_30, late_90 = sum(1 for d in days if d >= 1), sum(1 for d in days if d >= 3)
            extra = {"defaults": rng.randint(late_90, len(days))} if build is vintage_month else {}
            rows += build(key, len(days), late_30, late_90, **extra)
    return rows


def test_month_check_equals_brute_force() -> None:
    rng = random.Random(9900001)
    with_leak = 0
    for case in range(1500):
        rows = random_month(rng)
        hidden: set[RowId] = set()
        for item in rows:
            if item.measure == LATE[0] and rng.random() < 0.7:
                rates = LATE if item.table == STATE else rng.choice((LATE, LATE[:1], LATE[1:]))
                hidden |= month_cells(item.table, item.grain[0], rates)
        expected = certain_cells(month_worlds(rows, hidden))
        balance = {cell._replace(measure=cell.measure.replace("loans", "balance")) for cell in hidden}
        all_hidden = hidden | {cell for cell in balance if cell.table == DELINQUENCY}
        assert proven_certain(rows, all_hidden) == names(expected), f"case {case}"
        with_leak += bool(expected)
    assert 300 < with_leak < 1400


def test_chosen_months_are_safe_by_brute_force() -> None:
    rng = random.Random(9900002)
    checked = 0
    for case in range(1500):
        rows = without_early_months(random_month(rng), 3)
        hidden = choose_hidden(rows, 3)
        rates = {cell for cell in hidden if cell.measure in LATE}
        if rates and not prove(rows, hidden, 3):
            assert not certain_cells(month_worlds(rows, rates)), f"case {case}"
            checked += 1
    assert checked > 200


class SmallGroup:
    """One segment: credit exits, sold loans and other loans, and the age at which each loan defaults."""

    def __init__(self, rng: random.Random, ages: int) -> None:
        self.exits = [rng.randrange(ages) for _ in range(rng.choice((0, 0, 1)))]
        self.sold = [rng.choice((None, rng.randrange(ages))) for _ in range(rng.choice((0, 0, 1, 2)))]
        self.others = [rng.choice((None, None, rng.randrange(ages))) for _ in range(rng.randint(0, 2))]

    @property
    def loans(self) -> int:
        return len(self.exits) + len(self.sold) + len(self.others)

    def defaults(self, ages: int) -> list[int]:
        known = [age for age in (*self.exits, *self.sold, *self.others) if age is not None]
        return [sum(1 for default in known if default <= age) for age in range(ages)]


def small_curve(rng: random.Random, ages: int) -> tuple[list[AggRow], dict[int, SmallGroup], int, int]:
    groups = {segment: SmallGroup(rng, ages) for segment in (1, 2, 3)}
    unplaced = [rng.choice((True, False)) for _ in range(rng.choice((0, 0, 1)))]
    groups[1].others += [0 if defaulted else None for defaulted in unplaced]
    sold_exits = sum(len(group.sold) for group in groups.values()) + len(unplaced)
    sold_defaults = sum(1 for group in groups.values() for age in group.sold if age is not None) + sum(unplaced)
    rows = curve(2015, {segment: (group.loans, group.defaults(ages)) for segment, group in groups.items()})
    total = int(rows[-1].numerator or 0)
    rows = [
        *rows[:-1],
        count("agg_default_outcome", (2015, 2015, OUTCOME), "defaults", total - sold_defaults),
        count("agg_default_outcome", (2015, 2015, "sold (code 15)"), "defaults", sold_defaults),
        count("agg_exit", (2015, "15"), "loans", sold_exits),
    ]
    for segment, group in groups.items():
        rows += loss_cell(2015, segment, "main", 0, 0, no_loss=len(group.exits))
        rows += loss_cell(2015, segment, "code 15", 0, len(group.sold))
    return rows, groups, sold_exits, sold_defaults


def curve_worlds(
    rows: list[AggRow],
    groups: dict[int, SmallGroup],
    sold_exits: int,
    sold_defaults: int,
    hidden: set[RowId],
    ages: int,
) -> Iterator[dict[RowId, int]]:
    """Every set of curves that never fall and fit the shown rows and all public counts."""
    index = {item.row_id: int(item.numerator or 0) for item in rows if item.table == CURVE}
    cells = {(segment, age): RowId(CURVE, (2015, segment, age), RATE) for segment in range(4) for age in range(ages)}
    unplaced = sold_exits - sum(len(group.sold) for group in groups.values())
    options = []
    for segment, group in groups.items():
        paths = [
            path
            for path in product(range(group.loans + 1), repeat=ages)
            if list(path) == sorted(path)
            and path[-1] >= len(group.exits)
            and all(cells[segment, age] in hidden or path[age] == index[cells[segment, age]] for age in range(ages))
        ]
        options.append(paths)
    for combination in product(*options):
        totals = [sum(path[age] for path in combination) for age in range(ages)]
        if totals[-1] != index[cells[0, ages - 1]]:
            continue
        if any(cells[0, age] not in hidden and totals[age] != index[cells[0, age]] for age in range(ages)):
            continue
        fewest = most = 0
        for group, path in zip(groups.values(), combination, strict=True):
            free = path[-1] - len(group.exits)
            most += min(len(group.sold), free)
            fewest += max(0, free - len(group.others))
        if fewest <= sold_defaults <= most + unplaced:
            curves = {0: totals, **dict(zip(groups, combination, strict=True))}
            yield {cell: curves[segment][age] for (segment, age), cell in cells.items() if cell in hidden}


def test_curve_check_equals_brute_force() -> None:
    rng = random.Random(9900003)
    ages = 2
    with_leak = 0
    for case in range(1500):
        rows, groups, sold_exits, sold_defaults = small_curve(rng, ages)
        closed = rng.sample((1, 2, 3), rng.choice((1, 2, 2, 3)))
        hidden = curve_cells(2015, closed, list(range(ages))) | curve_cells(2015, [0], [0] * rng.choice((0, 1)))
        expected = certain_cells(curve_worlds(rows, groups, sold_exits, sold_defaults, hidden, ages))
        found = proven_certain(rows, hidden)
        at_last_age = names({cell for cell in expected if cell.grain[2] == ages - 1})
        assert {name for name in found if f", {ages - 1})" in name} == at_last_age, f"case {case}"
        # A value that is known at the last age limits the earlier ages too. The proof reports the last age then.
        assert found <= names(expected), f"case {case}"
        assert bool(found) == bool(expected), f"case {case}"
        with_leak += bool(expected)
    assert 300 < with_leak < 1450


def test_chosen_curves_are_safe_by_brute_force() -> None:
    rng = random.Random(9900004)
    checked = 0
    for case in range(2000):
        rows, groups, sold_exits, sold_defaults = small_curve(rng, 3)
        hidden = choose_hidden(rows, 3)
        cells = {cell for cell in hidden if cell.table == CURVE}
        if cells and not prove(rows, hidden, 3):
            assert not certain_cells(curve_worlds(rows, groups, sold_exits, sold_defaults, cells, 3)), f"case {case}"
            checked += 1
    assert checked > 200
