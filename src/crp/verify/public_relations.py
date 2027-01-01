"""What a reader of the public version can work out (check 7). Written without the code of src/crp/export.

The reader is assumed to know every count and every denominator. A numerator that is hidden must then not follow from
the sums that connect the shown ones, and not from the fact that a number of loans lies between 0 and the denominator.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import NamedTuple

MIN_LOANS = 10
LOAN_RATES = ("rate_30_plus_loans", "rate_90_plus_loans")
GRAINS = {
    "delinquency_month": ("vintage", "month_key"),
    "default_curve": ("vintage", "segment_key", "loan_age"),
    "loss_segment": ("vintage", "segment_key", "loss_type"),
    "exit": ("vintage", "exit_code"),
    "default_outcome": ("vintage", "default_year", "outcome"),
    "forbearance_year": ("vintage", "year", "forbearance_group"),
    "state_month": ("state_key", "month_key"),
}


class Cell(NamedTuple):
    table: str
    grain: tuple
    measure: str

    def __str__(self) -> str:
        return f"{self.table} {', '.join(map(str, self.grain))} {self.measure}"


class Facts(NamedTuple):
    """The private numbers of a cell, and whether the public version hides it."""

    numerator: Decimal
    loans: int
    hidden: bool


class Relation(NamedTuple):
    """The numerators of `left` and of `right` have the same sum. Relations of one group are solved together."""

    group: tuple
    left: tuple[Cell, ...]
    right: tuple[Cell, ...]


Cells = dict[Cell, Facts]


def without_early_months(private: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Leave out the months that the public version must not have (D31). Here the loans of the states are counted."""
    active: dict[date, int] = defaultdict(int)
    for row in private["state_month"]:
        if row["measure"] == "active_loans":
            active[row["month_key"]] += row["loans_behind"]
    start = min((month for month in active if active[month] >= MIN_LOANS), default=date.max)
    return {
        name: [row for row in rows if "month_key" not in row or row["month_key"] >= start]
        for name, rows in private.items()
    }


def cells_of(private: dict[str, list[dict]], public: dict[str, list[dict]]) -> Cells:
    """Join the private and the public tables. Keys are the table names without gold.agg_ or gold.pub_."""
    hidden = {_cell(name, row) for name, rows in public.items() for row in rows if row["is_hidden"]}
    return {
        cell: Facts(row["numerator"], row["loans_behind"], cell in hidden)
        for name, rows in private.items()
        for row in rows
        if (cell := _cell(name, row)) and row["numerator"] is not None
    }


def _cell(name: str, row: dict) -> Cell:
    return Cell(name, tuple(row[column] for column in GRAINS[name]), row["measure"])


def relations_of(cells: Iterable[Cell]) -> list[Relation]:
    """List every "total = sum of parts" between the measures."""
    totals, parts = defaultdict(list), defaultdict(list)
    for cell in cells:
        if cell.table == "default_curve":
            vintage, segment, age = cell.grain
            (parts if segment else totals)["curve", vintage, age].append(cell)
        elif cell.table == "state_month" and cell.measure in LOAN_RATES:
            parts["month", cell.grain[1], cell.measure].append(cell)
        elif cell.table == "delinquency_month" and cell.measure in LOAN_RATES:
            totals["month", cell.grain[1], cell.measure].append(cell)
        elif cell.table == "loss_segment" and cell.measure == "total_loss":
            vintage, segment, loss_type = cell.grain
            (parts if segment else totals)["loss", vintage, loss_type].append(cell)
            if not segment and loss_type == "main":
                totals["loss", vintage, "by default year"].append(cell)
        elif cell.table == "forbearance_year" and cell.measure == "net_loss":
            parts["loss", cell.grain[0], "by default year"].append(cell)
    # The loss sums of one vintage share the total of all segments, so they belong to one group.
    return [
        Relation(key[:2] if key[0] == "loss" else key, tuple(totals[key]), tuple(parts[key]))
        for key in sorted(totals.keys() & parts.keys(), key=str)
    ]


def leaks_of(cells: Cells) -> Iterator[str]:
    """Name every hidden numerator that can be worked out, with the reason."""
    for cell, facts in cells.items():
        if cell.measure == "rate_90_plus_loans" and facts.hidden:
            late = cells[cell._replace(measure="rate_30_plus_loans")]
            if not late.hidden and late.numerator == 0:
                yield f"{cell}: must be 0, because nobody is 30 days late"
    groups = defaultdict(list)
    for relation in relations_of(cells):
        groups[relation.group].append(relation)
    known_totals = _totals_known_from_counts(cells)
    minimum = _known_minimum(cells)
    for relations in groups.values():
        hidden = {
            str(cell): cell
            for relation in relations
            for cell in (*relation.left, *relation.right)
            if cells[cell].hidden and cell not in known_totals
        }
        if not hidden:
            continue
        equations = [
            {str(cell): sign for sign, side in ((1, left), (-1, right)) for cell in side}
            for _, left, right in relations
        ]
        for name in sorted(derivable(equations, set(hidden))):
            yield f"{name}: follows from the shown values"
        for relation in relations:
            yield from _limits(relation, cells, known_totals, minimum)


def _limits(relation: Relation, cells: Cells, known: set[Cell], minimum: dict[Cell, int]) -> Iterator[str]:
    """Look at the hidden cells of one sum whose rest is known."""
    left = [cell for cell in relation.left if cells[cell].hidden and cell not in known]
    right = [cell for cell in relation.right if cells[cell].hidden and cell not in known]
    if bool(left) == bool(right):
        return  # nothing hidden, or hidden cells on both sides, so the sum of the hidden ones is not known
    hidden = left or right
    loans = sum(cells[cell].loans for cell in hidden)
    if loans < MIN_LOANS:
        yield f"{hidden[0]}: the hidden cells of this sum come from fewer than {MIN_LOANS} loans together"
    if relation.group[0] == "loss":
        return  # a loss can be negative and has no upper limit
    rest = sum(cells[cell].numerator for cell in hidden)
    for cell in hidden:
        others = [other for other in hidden if other != cell]
        lowest = max(minimum.get(cell, 0), rest - sum(cells[other].loans for other in others))
        highest = min(cells[cell].loans, rest - sum(minimum.get(other, 0) for other in others))
        if lowest >= highest:
            yield f"{cell}: only one value is possible"


def _last_ages(cells: Cells) -> dict[int, int]:
    ages: dict[int, int] = {}
    for cell in cells:
        if cell.table == "default_curve":
            ages[cell.grain[0]] = max(ages.get(cell.grain[0], 0), cell.grain[2])
    return ages


def _totals_known_from_counts(cells: Cells) -> set[Cell]:
    """At the last age the curve of a vintage has reached all its defaults, and agg_default_outcome shows that count."""
    ages = _last_ages(cells)
    return {cell for cell in cells if cell.table == "default_curve" and cell.grain[1:] == (0, ages[cell.grain[0]])}


def _known_minimum(cells: Cells) -> dict[Cell, int]:
    """At the last age a group has at least as many defaults as credit exits, and those counts are shown."""
    exits = defaultdict(int)
    for cell, facts in cells.items():
        counted = cell.measure in ("loans_with_loss", "credit_exits_without_loss")
        if cell.table == "loss_segment" and counted and cell.grain[2] == "main":
            exits[cell.grain[:2]] += int(facts.numerator)
    ages = _last_ages(cells)
    return {
        cell: exits[cell.grain[:2]]
        for cell in cells
        if cell.table == "default_curve" and cell.grain[2] == ages[cell.grain[0]]
    }


def derivable(equations: list[dict[str, int]], hidden: set[str]) -> set[str]:
    """Return the hidden cells that the shown cells determine (Appendix C of the build specification)."""
    names = sorted(hidden)
    rows = [[Fraction(equation.get(name, 0)) for name in names] for equation in equations]
    rows = [row for row in rows if any(row)]
    lead = 0
    for column in range(len(names)):
        pivot = next((i for i in range(lead, len(rows)) if rows[i][column]), None)
        if pivot is None:
            continue
        rows[lead], rows[pivot] = rows[pivot], rows[lead]
        rows[lead] = [value / rows[lead][column] for value in rows[lead]]
        for i in range(len(rows)):
            if i != lead and rows[i][column]:
                factor = rows[i][column]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[lead], strict=True)]
        lead += 1
    return {names[next(i for i, value in enumerate(row) if value)] for row in rows if sum(map(bool, row)) == 1}
