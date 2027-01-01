"""Choose the values that the public version hides (BRL-18, AC-36).

The version starts with the first month in which enough loans are active (D31).
First every small value is hidden. Then more values are hidden until no hidden one can be worked out from the values
that stay visible. public_proof.py checks the result with other methods. Do not share decision logic between the two.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import date
from itertools import permutations
from typing import NamedTuple

from crp.export.agg_rows import AggRow, RowId

Rows = dict[RowId, AggRow]

HIDEABLE_TYPES = {"rate", "total", "average", "severity"}
LOSS_CELL = ("total_loss", "average_loss", "severity")
RATE_30, RATE_90 = "rate_30_plus_loans", "rate_90_plus_loans"
BALANCE_30, BALANCE_90 = "rate_30_plus_balance", "rate_90_plus_balance"
ALL_LOANS = 0
MONTH_TABLES = ("agg_delinquency_month", "agg_state_month")


def without_early_months(rows: Iterable[AggRow], min_loans: int) -> list[AggRow]:
    """Leave out the months before the first one in which enough loans are active, all vintages together.

    At that time no loan can be 90 days late yet, so hiding such a rate would not keep it secret (D31).
    """
    rows = list(rows)
    active: Counter[date] = Counter()
    for row in rows:
        if row.table == "agg_delinquency_month" and row.measure == "active_loans":
            active[row.grain[1]] += row.loans_behind or 0
    start = min((month for month, loans in active.items() if loans >= min_loans), default=date.max)
    return [row for row in rows if row.table not in MONTH_TABLES or row.grain[1] >= start]


def choose_hidden(rows: Iterable[AggRow], min_loans: int) -> set[RowId]:
    """Return the ids of all rows that the public version must hide."""
    book = {row.row_id: row for row in rows}
    hidden = {row_id for row_id, row in book.items() if _is_small(row, min_loans)}
    hidden |= _loss_cells_to_hide(book, hidden, min_loans)
    hidden |= _curve_rows_to_hide(book, min_loans)
    hidden |= _month_rates_to_hide(book, hidden, min_loans)
    hidden |= _balance_rates_to_hide(book, hidden, min_loans)
    return hidden


def _is_small(row: AggRow, min_loans: int) -> bool:
    return row.measure_type in HIDEABLE_TYPES and 1 <= (row.loans_behind or 0) < min_loans


def _count(book: Rows, table: str, grain: tuple, measure: str) -> int:
    row = book.get(RowId(table, grain, measure))
    return int(row.numerator or 0) if row else 0


def _smallest_first(loans: dict) -> list:
    return sorted((key for key, count in loans.items() if count), key=lambda key: (loans[key], key))


# --- Losses. They can be negative, so only the sums matter. ---


def _loss_cells_to_hide(book: Rows, small: set[RowId], min_loans: int) -> set[RowId]:
    segments: dict[tuple, dict[tuple, int]] = defaultdict(dict)
    years: dict[int, dict[tuple, int]] = defaultdict(dict)
    for row_id, row in book.items():
        if row_id.table == "agg_loss_segment" and row_id.measure == "total_loss":
            vintage, segment, loss_type = row_id.grain
            if segment != ALL_LOANS:
                segments[vintage, loss_type][row_id.grain] = row.loans_behind or 0
        elif row_id.table == "agg_forbearance_year" and row_id.measure == "net_loss":
            years[row_id.grain[0]][row_id.grain] = row.loans_behind or 0

    def total_is_hidden(vintage: int, loss_type: str) -> bool:
        return RowId("agg_loss_segment", (vintage, ALL_LOANS, loss_type), "total_loss") in small

    cells: set[tuple] = {row_id.grain for row_id in small if row_id.table == "agg_loss_segment"}
    for (vintage, loss_type), loans in segments.items():
        if not total_is_hidden(vintage, loss_type):
            cells |= _parts_to_hide(loans, min_loans)
    hidden = {RowId("agg_loss_segment", grain, measure) for grain in cells for measure in LOSS_CELL}
    for vintage, loans in years.items():
        if not total_is_hidden(vintage, "main"):
            hidden |= {RowId("agg_forbearance_year", grain, "net_loss") for grain in _parts_to_hide(loans, min_loans)}
    return hidden & book.keys()


def _parts_to_hide(loans: dict[tuple, int], min_loans: int) -> set[tuple]:
    """The total is shown, so the hidden parts together must be two or more cells with enough loans."""
    order = _smallest_first(loans)
    chosen = [key for key in order if loans[key] < min_loans]
    if not chosen:
        return set()
    for key in order[len(chosen) :]:
        if len(chosen) >= 2 and sum(loans[part] for part in chosen) >= min_loans:
            break
        chosen.append(key)
    return set(chosen)


# --- Default curve ---


class _Group(NamedTuple):
    """What public counts tell about the defaults of one segment at the last age."""

    loans: int
    defaults: int
    credit_exits: int  # each of them is a default
    sold: int  # exit code 15 with a loss value: a default or not

    @property
    def others(self) -> int:
        return max(0, self.loans - self.credit_exits - self.sold)


def _curve_rows_to_hide(book: Rows, min_loans: int) -> set[RowId]:
    curves: dict[int, dict[int, dict[int, AggRow]]] = defaultdict(lambda: defaultdict(dict))
    for row_id, row in book.items():
        if row_id.table == "agg_default_curve":
            vintage, segment, age = row_id.grain
            curves[vintage][segment][age] = row
    sold_defaults: dict[int, int] = defaultdict(int)
    for row_id, row in book.items():
        if row_id.table == "agg_default_outcome" and row_id.grain[2] == "sold (code 15)":
            sold_defaults[row_id.grain[0]] += int(row.numerator or 0)

    hidden: set[RowId] = set()
    for vintage, curve in curves.items():
        last_age = max(age for ages in curve.values() for age in ages)
        groups = {
            segment: _group_at_last_age(book, vintage, segment, ages[last_age])
            for segment, ages in curve.items()
            if segment != ALL_LOANS
        }
        sold_exits = _count(book, "agg_exit", (vintage, "15"), "loans")
        chosen = _groups_to_hide(groups, sold_exits, sold_defaults[vintage], min_loans)
        if not chosen:
            continue
        hidden |= {curve[segment][age].row_id for segment in chosen for age in curve[segment]}
        loans = sum(groups[segment].loans for segment in chosen)
        for age, row in curve.get(ALL_LOANS, {}).items():
            rest = sum(int(curve[segment][age].numerator or 0) for segment in chosen)
            # At the last age hiding All does not help: the default counts give the same number.
            if age != last_age and rest in (0, loans):
                hidden.add(row.row_id)
    return hidden


def _group_at_last_age(book: Rows, vintage: int, segment: int, row: AggRow) -> _Group:
    main, sold = (vintage, segment, "main"), (vintage, segment, "code 15")
    exits = _count(book, "agg_loss_segment", main, "loans_with_loss")
    exits += _count(book, "agg_loss_segment", main, "credit_exits_without_loss")
    sold_loans = _count(book, "agg_loss_segment", sold, "loans_with_loss")
    return _Group(row.loans_behind or 0, int(row.numerator or 0), exits, sold_loans)


def _groups_to_hide(groups: dict[int, _Group], sold_exits: int, sold_defaults: int, min_loans: int) -> set[int]:
    order = _smallest_first({segment: group.loans for segment, group in groups.items()})
    chosen = {segment for segment in order if groups[segment].loans < min_loans}
    if not chosen:
        return chosen
    for segment in order:
        if _groups_are_safe(groups, chosen, sold_exits, sold_defaults, min_loans):
            break
        chosen.add(segment)
    return chosen


def _groups_are_safe(
    groups: dict[int, _Group], chosen: set[int], sold_exits: int, sold_defaults: int, min_loans: int
) -> bool:
    hidden = [groups[segment] for segment in chosen]
    if len(hidden) < 2 or sum(group.loans for group in hidden) < min_loans:
        return False
    shown = [group for segment, group in groups.items() if segment not in chosen]
    rest = sum(group.defaults - group.credit_exits for group in hidden)

    # How many of the hidden sold loans defaulted: the shown groups and the public counts leave this range.
    sold_unplaced = max(0, sold_exits - sum(group.sold for group in groups.values()))
    most_elsewhere = sold_unplaced + sum(min(group.sold, group.defaults - group.credit_exits) for group in shown)
    least_elsewhere = sum(max(0, group.defaults - group.credit_exits - group.others) for group in shown)
    least_sold = max(0, sold_defaults - most_elsewhere)
    most_sold = sold_defaults - least_elsewhere

    def most_defaults(members: list[_Group]) -> int:
        sold = min(sum(group.sold for group in members), most_sold)
        return sold + min(sum(group.others for group in members), rest - least_sold)

    for index, group in enumerate(hidden):
        highest = min(rest, most_defaults([group]))
        lowest = max(0, rest - most_defaults(hidden[:index] + hidden[index + 1 :]))
        if highest <= lowest:
            return False
    return True


# --- Delinquency rates per month: states against vintages ---
#
# Every loan of a month is 90+ days late ("90"), 30 to 89 days late ("30") or current ("0"). The states and the vintages
# split the same loans, so each class has the same number of loans on both sides. A reader cannot tell two situations
# apart if one changes into the other by moving loans of hidden rows between classes while both sides stay equal.
# Such moves form a circle through the classes: "one row moves a loan from 90 to 0, another one from 0 to 90".

Move = tuple[str, str]
CLASSES = ("90", "30", "0")
MOVES: tuple[Move, ...] = tuple(permutations(CLASSES, 2))
CLASS_OF_RATE = {RATE_90: "90", RATE_30: "0"}  # a hidden 30+ rate hides how many loans are current


class _Late(NamedTuple):
    """One state or one vintage in one month."""

    loans: int
    late_30: int
    late_90: int
    most_90: int  # a loan that is 90+ has defaulted, and default counts are public

    @property
    def classes(self) -> dict[str, int]:
        return {"90": self.late_90, "30": self.late_30 - self.late_90, "0": self.loans - self.late_30}


class _Month(NamedTuple):
    states: dict[str, _Late]
    vintages: dict[int, _Late]


class _Choice(NamedTuple):
    states: set[str]
    vintage_rates: dict[int, set[str]]


def _month_rates_to_hide(book: Rows, small: set[RowId], min_loans: int) -> set[RowId]:
    hidden: set[RowId] = set()
    for month_key, month in _read_months(book).items():
        small_vintages = {
            vintage: {RATE_30, RATE_90}
            for vintage in month.vintages
            if RowId("agg_delinquency_month", (vintage, month_key), RATE_30) in small
        }
        choice = _choose_for_month(month, small_vintages, min_loans)
        for state in choice.states:
            hidden |= {RowId("agg_state_month", (state, month_key), rate) for rate in (RATE_30, RATE_90)}
        for vintage, rates in choice.vintage_rates.items():
            hidden |= {RowId("agg_delinquency_month", (vintage, month_key), rate) for rate in rates}
    return hidden


def _read_months(book: Rows) -> dict[date, _Month]:
    defaults: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for row_id, row in book.items():
        if row_id.table == "agg_default_outcome":
            vintage, year, _ = row_id.grain
            defaults[vintage][year] += int(row.numerator or 0)

    months: dict[date, _Month] = defaultdict(lambda: _Month({}, {}))
    for row_id, row in book.items():
        if row_id.measure != RATE_30:
            continue
        key, month_key = row_id.grain
        loans, late_30 = row.loans_behind or 0, int(row.numerator or 0)
        late_90 = _count(book, row_id.table, row_id.grain, RATE_90)
        if row_id.table == "agg_state_month":
            months[month_key].states[key] = _Late(loans, late_30, late_90, loans)
        else:
            so_far = sum(count for year, count in defaults[key].items() if year <= month_key.year)
            months[month_key].vintages[key] = _Late(loans, late_30, late_90, so_far)
    return months


def _choose_for_month(month: _Month, small_vintages: dict[int, set[str]], min_loans: int) -> _Choice:
    """Hide states only, if that is enough. Otherwise also the rates of one vintage: few rates, then few loans."""
    first = _add_states(month, small_vintages, min_loans)
    if _month_is_safe(month, first, min_loans):
        return first
    vintages = _smallest_first({vintage: late.loans for vintage, late in month.vintages.items()})
    for rates in ({RATE_90}, {RATE_30}, {RATE_30, RATE_90}):
        for vintage in vintages:
            if vintage in small_vintages:
                continue
            choice = _add_states(month, small_vintages | {vintage: rates}, min_loans)
            if _month_is_safe(month, choice, min_loans):
                return choice
    return first


def _add_states(month: _Month, vintage_rates: dict[int, set[str]], min_loans: int) -> _Choice:
    order = _smallest_first({state: late.loans for state, late in month.states.items()})
    choice = _Choice({state for state in order if month.states[state].loans < min_loans}, vintage_rates)
    for state in order:
        if _month_is_safe(month, choice, min_loans):
            break
        choice.states.add(state)
    return choice


def _month_is_safe(month: _Month, choice: _Choice, min_loans: int) -> bool:
    movers: dict[str, dict[Move, set]] = {"state": defaultdict(set), "vintage": defaultdict(set)}
    for state in choice.states:
        for move in _possible_moves(month.states[state], {RATE_30, RATE_90}):
            movers["state"][move].add(state)
    for vintage, rates in choice.vintage_rates.items():
        for source, target in _possible_moves(month.vintages[vintage], rates):
            # A vintage that moves a loan needs a state that makes the same move, so it closes a circle backwards.
            movers["vintage"][target, source].add(vintage)

    def can_move(move: Move, without: object = None) -> bool:
        return any(movers[side][move] - {without} for side in movers)

    def is_open(side: str, key: object, rate: str) -> bool:
        return any(
            CLASS_OF_RATE[rate] in move and key in movers[side][move] and _way_back(move, lambda m: can_move(m, key))
            for move in MOVES
        )

    hidden_rates = [("state", state, rate) for state in choice.states for rate in (RATE_30, RATE_90)]
    hidden_rates += [("vintage", vintage, rate) for vintage, rates in choice.vintage_rates.items() for rate in rates]
    if not all(is_open(*cell) for cell in hidden_rates):
        return False

    for rate in (RATE_30, RATE_90):
        if _sum_is_open(movers, CLASS_OF_RATE[rate], can_move):
            continue
        states = [month.states[state].loans for state in choice.states]
        vintages = [month.vintages[key].loans for key, rates in choice.vintage_rates.items() if rate in rates]
        if any(loans and (len(loans) < 2 or sum(loans) < min_loans) for loans in (states, vintages)):
            return False
    return True


def _possible_moves(late: _Late, hidden_rates: set[str]) -> list[Move]:
    if hidden_rates == {RATE_30, RATE_90}:
        free = CLASSES
    elif hidden_rates == {RATE_90}:
        free = ("90", "30")
    else:
        free = ("30", "0")
    has_room = late.late_90 < late.most_90
    return [
        (source, target)
        for source, target in permutations(free, 2)
        if late.classes[source] and (target != "90" or has_room)
    ]


def _way_back(move: Move, can_move: Callable[[Move], bool]) -> bool:
    source, target = move
    between = next(name for name in CLASSES if name not in move)
    return can_move((target, source)) or (can_move((target, between)) and can_move((between, source)))


def _sum_is_open(movers: dict[str, dict[Move, set]], name: str, can_move: Callable[[Move], bool]) -> bool:
    """True if the hidden states together can have another number of loans in this class."""
    others = [other for other in CLASSES if other != name]
    for source in others:
        for target in others:
            into, out = (source, name), (name, target)
            crosses = (movers["state"][into] and movers["vintage"][out]) or (
                movers["vintage"][into] and movers["state"][out]
            )
            if crosses and (source == target or can_move((target, source))):
                return True
    return False


# --- Balance rates ---


def _balance_rates_to_hide(book: Rows, hidden: set[RowId], min_loans: int) -> set[RowId]:
    result: set[RowId] = set()
    for row_id, row in book.items():
        if row_id.measure != RATE_30 or row_id.table != "agg_delinquency_month":
            continue
        late_30 = int(row.numerator or 0)
        late_90 = _count(book, row_id.table, row_id.grain, RATE_90)
        loans = row.loans_behind or 0
        # Active balance times a shown rate gives the dollars of each of these blocks.
        blocks = {
            (BALANCE_30, BALANCE_90): (late_90, late_30 - late_90, loans - late_30),
            (BALANCE_30,): (late_30, loans - late_30),
            (BALANCE_90,): (late_90, loans - late_90),
        }
        loan_rate = {BALANCE_30: RATE_30, BALANCE_90: RATE_90}
        shown: tuple[str, ...] = ()
        for measures, block_loans in blocks.items():
            loan_rates_shown = all(row_id._replace(measure=loan_rate[name]) not in hidden for name in measures)
            if loan_rates_shown and all(count == 0 or count >= min_loans for count in block_loans):
                shown = measures
                break
        result |= {row_id._replace(measure=name) for name in loan_rate if name not in shown}
    return result & book.keys()
