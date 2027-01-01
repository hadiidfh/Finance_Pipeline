"""Prove that no hidden value of the public version can be worked out (BRL-18, AC-36).

The proof plays a careful reader. The reader knows every public row, every count and every denominator, and that the
parts of a total add up to it. From this the reader narrows down each hidden value. A value with only one possibility
left is a finding.
This module shares no decision logic with hidden_values.py, so that it can find a mistake there.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise, takewhile

from crp.export.agg_rows import AggRow, RowId

Rows = dict[RowId, AggRow]
Equation = dict[RowId, int]

CURVE, DELINQUENCY, STATE = "agg_default_curve", "agg_delinquency_month", "agg_state_month"
LOSS, FORBEARANCE, OUTCOME, EXIT = "agg_loss_segment", "agg_forbearance_year", "agg_default_outcome", "agg_exit"
RATE = "cumulative_default_rate"
LATE_30, LATE_90 = "rate_30_plus_loans", "rate_90_plus_loans"
BALANCE_RATES = {"rate_30_plus_balance": LATE_30, "rate_90_plus_balance": LATE_90}
CLEARED = ("numerator", "denominator", "loans_behind", "value")
ALL_LOANS = 0

ONE_VALUE = "a reader can work it out: only one value is possible"


def prove_public(private_rows: Iterable[AggRow], public_rows: Iterable[AggRow], min_loans: int) -> list[str]:
    """Return one text per problem, without any hidden value. An empty list means that the public version is proven."""
    private_list, public_list = list(private_rows), list(public_rows)
    early = _early_months(private_list, min_loans)
    private_list = [row for row in private_list if _month_of(row) not in early]
    private = {row.row_id: row for row in private_list}
    public = {row.row_id: row for row in public_list}

    too_early = "is public, but fewer than {} loans were active until then"
    findings = [_text(row.row_id, too_early.format(min_loans)) for row in public_list if _month_of(row) in early]
    findings = findings or _find_other_rows(private_list, public_list, private, public)
    if findings:
        return sorted(findings)
    findings += _find_wrong_contents(private, public)
    findings += _find_small_values(private, public, min_loans)
    contradictions = _find_broken_sums(private)
    if contradictions:
        # Without correct sums, nothing below would mean anything.
        return sorted(findings + contradictions)

    hidden = {row_id for row_id, row in public.items() if row.is_hidden}
    leaks: dict[RowId, str] = {}
    for found in (
        _solve_equations(private, hidden),
        _check_curves(private, hidden, min_loans),
        _check_months(private, hidden, min_loans),
        _check_losses(private, hidden, min_loans),
    ):
        for row_id, reason in found.items():
            leaks.setdefault(row_id, reason)
    return sorted(findings + [_text(row_id, reason) for row_id, reason in leaks.items()])


def _text(row_id: RowId, reason: str) -> str:
    return f"{row_id.table} ({', '.join(str(part) for part in row_id.grain)}) {row_id.measure}: {reason}"


# --- The public rows are the private rows, with the right ones hidden ---


def _early_months(private_rows: list[AggRow], min_loans: int) -> set[date]:
    """The first months, until enough loans are active. The public version starts after them (D31)."""
    active: Counter[date] = Counter()
    for row in private_rows:
        if row.table == DELINQUENCY and row.measure == "active_loans":
            active[row.grain[1]] += int(row.numerator or 0)
    return set(takewhile(lambda month: active[month] < min_loans, sorted(active)))


def _month_of(row: AggRow) -> date | None:
    return row.grain[1] if row.table in (DELINQUENCY, STATE) else None


def _find_other_rows(private_list: list[AggRow], public_list: list[AggRow], private: Rows, public: Rows) -> list[str]:
    findings = [_text(row_id, "is missing in the public version") for row_id in private.keys() - public.keys()]
    findings += [_text(row_id, "is not in the private version") for row_id in public.keys() - private.keys()]
    for name, rows in (("private", private_list), ("public", public_list)):
        times = Counter(row.row_id for row in rows)
        findings += [_text(row_id, f"is {n} times in the {name} version") for row_id, n in times.items() if n > 1]
    return findings


def _find_wrong_contents(private: Rows, public: Rows) -> list[str]:
    findings = []
    for row_id, row in public.items():
        expected = private[row_id]._replace(is_hidden=row.is_hidden)
        if row.is_hidden:
            expected = expected._replace(**dict.fromkeys(CLEARED))
        elif row_id.measure in BALANCE_RATES:
            expected = expected._replace(numerator=None, denominator=None)
        wrong = [name for name in AggRow._fields if getattr(row, name) != getattr(expected, name)]
        if wrong:
            kind = "hidden" if row.is_hidden else "shown"
            findings.append(_text(row_id, f"wrong content in a {kind} row: {', '.join(wrong)}"))
    return findings


def _find_small_values(private: Rows, public: Rows, min_loans: int) -> list[str]:
    findings = []
    for row_id, row in private.items():
        is_hidden = public[row_id].is_hidden
        if row.measure_type in ("count", "economic"):
            if is_hidden:
                findings.append(_text(row_id, f"is hidden, but a row of type {row.measure_type} must be shown"))
        elif not is_hidden and row.loans_behind and row.loans_behind < min_loans:
            findings.append(_text(row_id, f"is shown, but comes from fewer than {min_loans} loans"))
    findings += _find_split_cells(public)
    for row_id in public:
        if row_id.table == DELINQUENCY and row_id.measure == LATE_30:
            findings += _find_small_balance_blocks(private, public, row_id.grain, min_loans)
    return findings


def _find_split_cells(public: Rows) -> list[str]:
    """Some values belong together: the three of a loss cell, and the two rates of a state in a month."""
    cells: dict[RowId, set[bool]] = defaultdict(set)
    for row_id, row in public.items():
        if row_id.table == LOSS and row.measure_type != "count":
            cells[row_id._replace(measure="total_loss")].add(row.is_hidden)
        elif row_id.table == STATE and row_id.measure in (LATE_30, LATE_90):
            cells[row_id._replace(measure=LATE_30)].add(row.is_hidden)
    reason = "the values of this cell must be hidden together"
    return [_text(row_id, reason) for row_id, states in cells.items() if len(states) > 1]


def _find_small_balance_blocks(private: Rows, public: Rows, grain: tuple, min_loans: int) -> list[str]:
    shown = [
        name
        for name in BALANCE_RATES
        if RowId(DELINQUENCY, grain, name) in public and not public[RowId(DELINQUENCY, grain, name)].is_hidden
    ]
    findings = []
    loans = private[RowId(DELINQUENCY, grain, LATE_30)].loans_behind or 0
    # Each shown rate is a cut through the loans, ordered from the latest payment to the current ones.
    cuts = [0, loans]
    for name in shown:
        loan_rate = RowId(DELINQUENCY, grain, BALANCE_RATES[name])
        cuts.append(_number(private, loan_rate))
        if public[loan_rate].is_hidden:
            findings.append(_text(RowId(DELINQUENCY, grain, name), f"is shown, but {loan_rate.measure} is hidden"))
    cuts.sort()
    blocks = [upper - lower for lower, upper in pairwise(cuts)]
    if shown and any(0 < block < min_loans for block in blocks):
        reason = f"the shown balance rates separate a balance of fewer than {min_loans} loans"
        findings.append(_text(RowId(DELINQUENCY, grain, shown[0]), reason))
    return findings


# --- Totals and their parts ---


def _number(rows: Rows, row_id: RowId) -> int:
    row = rows.get(row_id)
    return int(row.numerator or 0) if row else 0


def _defaults_by_year(rows: Rows) -> dict[int, Counter]:
    """Public default counts: vintage -> default year -> loans."""
    result: dict[int, Counter] = defaultdict(Counter)
    for row_id in rows:
        if row_id.table == OUTCOME:
            vintage, year, _ = row_id.grain
            result[vintage][year] += _number(rows, row_id)
    return result


def _last_ages(rows: Rows) -> dict[int, int]:
    result: dict[int, int] = {}
    for table, grain, _ in rows:
        if table == CURVE:
            result[grain[0]] = max(grain[2], result.get(grain[0], 0))
    return result


def _equations(rows: Rows) -> list[Equation]:
    """Every "total = sum of parts" as coefficients that sum to zero."""
    equations: dict[tuple, Equation] = defaultdict(dict)
    for row_id in rows:
        table, grain, measure = row_id
        if table == CURVE:
            vintage, segment, age = grain
            equations[CURVE, vintage, age][row_id] = 1 if segment == ALL_LOANS else -1
        elif table in (STATE, DELINQUENCY) and measure in (LATE_30, LATE_90):
            equations[STATE, grain[1], measure][row_id] = 1 if table == DELINQUENCY else -1
        elif table == LOSS and measure == "total_loss":
            vintage, segment, loss_type = grain
            equations[LOSS, vintage, loss_type][row_id] = 1 if segment == ALL_LOANS else -1
            if segment == ALL_LOANS and loss_type == "main":
                equations[FORBEARANCE, vintage][row_id] = 1
        elif table == FORBEARANCE and measure == "net_loss":
            equations[FORBEARANCE, grain[0]][row_id] = -1
    # An equation needs both sides. A few rows without their total say nothing.
    return [equation for equation in equations.values() if len(set(equation.values())) == 2]


def _find_broken_sums(private: Rows) -> list[str]:
    findings = []
    for equation in _equations(private):
        if sum(sign * (private[row_id].numerator or Decimal(0)) for row_id, sign in equation.items()):
            total = min(row_id for row_id, sign in equation.items() if sign == 1)
            findings.append(_text(total, "the private tables disagree: the parts do not add up to the total"))
    defaults = _defaults_by_year(private)
    for vintage, age in _last_ages(private).items():
        total = RowId(CURVE, (vintage, ALL_LOANS, age), RATE)
        if total in private and _number(private, total) != defaults[vintage].total():
            findings.append(_text(total, "the private tables disagree: the last age and the default counts differ"))
    return findings


# --- Check (a): linear equations, Appendix C of the build specification ---


def _solve_equations(private: Rows, hidden: set[RowId]) -> dict[RowId, str]:
    equations = [
        {row_id: sign for row_id, sign in equation.items() if row_id in hidden} for equation in _equations(private)
    ]
    # The default counts are public, and they give the numerator of All at the last age.
    equations += [{RowId(CURVE, (vintage, ALL_LOANS, age), RATE): 1} for vintage, age in _last_ages(private).items()]
    found: set[RowId] = set()
    for part in _connected_parts(equations):
        found |= derivable(part, {row_id for equation in part for row_id in equation if row_id in hidden})
    return dict.fromkeys(found, "a reader can work it out: it follows from the totals")


def _connected_parts(equations: list[Equation]) -> list[list[Equation]]:
    """Split the equations into groups that share no cell, because the time grows fast with the size."""
    leader: dict[RowId, RowId] = {}

    def find(cell: RowId) -> RowId:
        while leader.setdefault(cell, cell) != cell:
            leader[cell] = leader[leader[cell]]
            cell = leader[cell]
        return cell

    for equation in equations:
        cells = list(equation)
        for cell in cells[1:]:
            leader[find(cell)] = find(cells[0])
    parts: dict[RowId, list[Equation]] = defaultdict(list)
    for equation in equations:
        if equation:
            parts[find(next(iter(equation)))].append(equation)
    return list(parts.values())


def derivable(equations: list[Equation], hidden: set[RowId]) -> set[RowId]:
    """Return the hidden cells that the shown cells determine. Each equation sums to zero."""
    cols = sorted(hidden)
    rows = [[Fraction(eq.get(c, 0)) for c in cols] for eq in equations]
    rows = [r for r in rows if any(r)]
    lead = 0
    for c in range(len(cols)):
        pivot = next((i for i in range(lead, len(rows)) if rows[i][c]), None)
        if pivot is None:
            continue
        rows[lead], rows[pivot] = rows[pivot], rows[lead]
        rows[lead] = [x / rows[lead][c] for x in rows[lead]]
        for i in range(len(rows)):
            if i != lead and rows[i][c]:
                k = rows[i][c]
                rows[i] = [a - k * b for a, b in zip(rows[i], rows[lead], strict=True)]
        lead += 1
    return {cols[next(i for i, x in enumerate(r) if x)] for r in rows if sum(1 for x in r if x) == 1}


# --- Check (b): what a reader knows about counts, which have limits ---


class _Knowledge:
    """The possible range of each number, and the rules between the numbers."""

    def __init__(self) -> None:
        self.low: dict[object, int] = {}
        self.high: dict[object, int] = {}
        self._sums: list[tuple[object, int, list]] = []
        self._orders: list[tuple[object, object]] = []

    def number(self, name: object, low: int, high: int) -> None:
        self.low[name], self.high[name] = low, high

    def sum(self, total: object, constant: int, parts: list) -> None:
        """total = constant + all parts"""
        self._sums.append((total, constant, parts))

    def order(self, smaller: object, larger: object) -> None:
        self._orders.append((smaller, larger))

    def is_certain(self, name: object) -> bool:
        return self.low[name] >= self.high[name]

    def is_possible(self, name: object, value: int) -> bool:
        return self.low[name] <= value <= self.high[name]

    def narrow(self) -> None:
        """Apply the rules again and again until no range gets smaller."""
        changed = True
        while changed:
            changed = False
            for total, constant, parts in self._sums:
                lows, highs = sum(self.low[p] for p in parts), sum(self.high[p] for p in parts)
                changed |= self._limit(total, constant + lows, constant + highs)
                rest_low, rest_high = self.low[total] - constant, self.high[total] - constant
                limits = [
                    (part, rest_low - highs + self.high[part], rest_high - lows + self.low[part]) for part in parts
                ]
                for part, low, high in limits:
                    changed |= self._limit(part, low, high)
            for smaller, larger in self._orders:
                changed |= self._limit(smaller, self.low[smaller], self.high[larger])
                changed |= self._limit(larger, self.low[smaller], self.high[larger])

    def _limit(self, name: object, low: int, high: int) -> bool:
        if self.low[name] > self.high[name] or (low <= self.low[name] and high >= self.high[name]):
            return False
        self.low[name], self.high[name] = max(low, self.low[name]), min(high, self.high[name])
        return True


# --- Default curve ---


def _check_curves(private: Rows, hidden: set[RowId], min_loans: int) -> dict[RowId, str]:
    ages: dict[int, dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
    for table, grain, _ in private:
        if table == CURVE:
            vintage, segment, age = grain
            ages[vintage][segment].add(age)
    leaks: dict[RowId, str] = {}
    defaults = _defaults_by_year(private)
    for vintage, segments in ages.items():
        curve = _Curve(private, hidden, vintage, segments, defaults[vintage].total())
        leaks |= curve.check_groups(min_loans)
        leaks |= curve.check_last_age()
        leaks |= curve.check_earlier_ages()
    return leaks


class _Curve:
    def __init__(
        self, private: Rows, hidden: set[RowId], vintage: int, ages: dict[int, set[int]], all_defaults: int
    ) -> None:
        self.private = private
        self.hidden = hidden
        self.vintage = vintage
        self.ages = ages
        self.all_defaults = all_defaults
        self.last_age = max(age for group_ages in ages.values() for age in group_ages)
        self.groups = sorted(segment for segment in ages if segment != ALL_LOANS)
        self.closed = [segment for segment in self.groups if self._cell(segment, self.last_age) in hidden]
        self.open = [segment for segment in self.groups if segment not in self.closed]

    def _cell(self, segment: int, age: int) -> RowId:
        return RowId(CURVE, (self.vintage, segment, age), RATE)

    def _loans(self, segment: int) -> int:
        row = self.private.get(self._cell(segment, self.last_age))
        return (row.loans_behind or 0) if row else 0

    def _shown_defaults(self, age: int) -> int:
        return sum(_number(self.private, self._cell(segment, age)) for segment in self.open)

    def _loss_count(self, segment: int, loss_type: str, measure: str) -> int:
        return _number(self.private, RowId(LOSS, (self.vintage, segment, loss_type), measure))

    def check_groups(self, min_loans: int) -> dict[RowId, str]:
        leaks = {}
        for segment in self.groups:
            hidden_ages = {age for age in self.ages[segment] if self._cell(segment, age) in self.hidden}
            if hidden_ages and hidden_ages != self.ages[segment]:
                reason = "is hidden at some ages only. The curve never falls, so the other ages limit it"
                leaks[self._cell(segment, min(hidden_ages))] = reason
        loans = sum(self._loans(segment) for segment in self.closed)
        if self.closed and (len(self.closed) < 2 or loans < min_loans):
            leaks[self._cell(self.closed[0], self.last_age)] = _small_rest(len(self.closed), loans)
        return leaks

    def check_last_age(self) -> dict[RowId, str]:
        """All is known here from the default counts, and the exit counts say more about each group."""
        known = _Knowledge()
        exits = {
            segment: self._loss_count(segment, "main", "loans_with_loss")
            + self._loss_count(segment, "main", "credit_exits_without_loss")
            for segment in self.groups
        }
        sold = {segment: self._loss_count(segment, "code 15", "loans_with_loss") for segment in self.groups}
        for segment in self.groups:
            loans, shown = self._loans(segment), _number(self.private, self._cell(segment, self.last_age))
            is_closed = segment in self.closed
            known.number(("defaults", segment), 0 if is_closed else shown, loans if is_closed else shown)
            # Defaults of a group = credit exits + sold loans that defaulted + other defaults.
            known.number(("sold", segment), 0, sold[segment])
            known.number(("other", segment), 0, max(0, loans - exits[segment] - sold[segment]))
            known.sum(("defaults", segment), exits[segment], [("sold", segment), ("other", segment)])

        most = self.all_defaults
        rest = most - self._shown_defaults(self.last_age)
        known.number("defaults of hidden groups", rest, rest)
        known.number("sold of hidden groups", 0, sum(sold[segment] for segment in self.closed))
        known.number("other of hidden groups", 0, most)
        known.sum("defaults of hidden groups", 0, [("defaults", segment) for segment in self.closed])
        known.sum(
            "defaults of hidden groups",
            sum(exits[segment] for segment in self.closed),
            ["sold of hidden groups", "other of hidden groups"],
        )
        known.sum("sold of hidden groups", 0, [("sold", segment) for segment in self.closed])
        known.sum("other of hidden groups", 0, [("other", segment) for segment in self.closed])

        sold_exits = _number(self.private, RowId(EXIT, (self.vintage, "15"), "loans"))
        sold_defaults = sum(
            _number(self.private, row_id)
            for row_id in self.private
            if row_id.table == OUTCOME and row_id.grain[0] == self.vintage and row_id.grain[2] == "sold (code 15)"
        )
        known.number("sold without a loss value", 0, max(0, sold_exits - sum(sold.values())))
        known.number("sold defaults", sold_defaults, sold_defaults)
        parts = ["sold of hidden groups", "sold without a loss value", *(("sold", segment) for segment in self.open)]
        known.sum("sold defaults", 0, parts)
        known.narrow()
        return {
            self._cell(segment, self.last_age): ONE_VALUE
            for segment in self.closed
            if known.is_certain(("defaults", segment))
        }

    def check_earlier_ages(self) -> dict[RowId, str]:
        """The hidden groups together never fall with age, so a hidden All row lies between its neighbours."""
        if not self.closed:
            return {}
        ages = sorted(self.ages[ALL_LOANS])
        rest: dict[int, int] = {}
        for age in ages:
            if age == self.last_age:
                rest[age] = self.all_defaults - self._shown_defaults(age)
            elif self._cell(ALL_LOANS, age) not in self.hidden:
                rest[age] = _number(self.private, self._cell(ALL_LOANS, age)) - self._shown_defaults(age)
        next_known: dict[int, int] = {}
        upper = sum(self._loans(segment) for segment in self.closed)
        for age in reversed(ages):
            upper = rest.get(age, upper)
            next_known[age] = upper

        leaks = {}
        loans = sum(self._loans(segment) for segment in self.closed)
        lower = 0
        for age in ages:
            lower = rest.get(age, lower)
            if lower != next_known[age]:
                continue
            if age not in rest:
                leaks[self._cell(ALL_LOANS, age)] = ONE_VALUE
            if lower in (0, loans):
                leaks |= {self._cell(segment, age): ONE_VALUE for segment in self.closed}
        return leaks


def _small_rest(cells: int, loans: int) -> str:
    return f"the hidden rest of a known total is too small: {cells} cell(s) with {loans} loans together"


# --- Delinquency rates per month: states against vintages ---


def _check_months(private: Rows, hidden: set[RowId], min_loans: int) -> dict[RowId, str]:
    months: dict[object, dict[str, list[tuple]]] = defaultdict(lambda: {STATE: [], DELINQUENCY: []})
    hidden_months = set()
    for table, grain, measure in private:
        if table in (STATE, DELINQUENCY) and measure == LATE_30:
            months[grain[1]][table].append(grain)
            if any(RowId(table, grain, rate) in hidden for rate in (LATE_30, LATE_90)):
                hidden_months.add(grain[1])
    defaults = _defaults_by_year(private)
    leaks: dict[RowId, str] = {}
    for month in hidden_months:
        if all(months[month].values()):
            leaks |= _check_month(private, hidden, months[month], defaults, min_loans)
    return leaks


def _check_month(
    private: Rows, hidden: set[RowId], grains: dict[str, list[tuple]], defaults: dict[int, Counter], min_loans: int
) -> dict[RowId, str]:
    known = _Knowledge()
    shown_sum: Counter = Counter()
    closed: dict[str, list[tuple]] = {STATE: [], DELINQUENCY: []}
    for table, table_grains in grains.items():
        for grain in table_grains:
            cells = {rate: RowId(table, grain, rate) for rate in (LATE_30, LATE_90)}
            if not any(cell in hidden for cell in cells.values()):
                for rate, cell in cells.items():
                    shown_sum[table, rate] += _number(private, cell)
                continue
            closed[table].append(grain)
            loans = private[cells[LATE_30]].loans_behind or 0
            for cell in cells.values():
                number = _number(private, cell)
                known.number(cell, *((0, loans) if cell in hidden else (number, number)))
            known.order(cells[LATE_90], cells[LATE_30])
            if table == DELINQUENCY and cells[LATE_90] in hidden:
                # A loan that is 90+ days late has defaulted, and the defaults of each year are public.
                vintage, month = grain
                so_far = sum(count for year, count in defaults[vintage].items() if year <= month.year)
                known.number(cells[LATE_90], 0, min(loans, so_far))

    for table, table_grains in closed.items():
        loans = sum(private[RowId(table, grain, LATE_30)].loans_behind or 0 for grain in table_grains)
        for rate in (LATE_30, LATE_90):
            known.number((table, rate), 0, loans)
            known.sum((table, rate), 0, [RowId(table, grain, rate) for grain in table_grains])
        known.order((table, LATE_90), (table, LATE_30))
    for rate in (LATE_30, LATE_90):
        # Hidden vintages + shown vintages = hidden states + shown states
        difference = shown_sum[STATE, rate] - shown_sum[DELINQUENCY, rate]
        known.sum((DELINQUENCY, rate), difference, [(STATE, rate)])
    known.narrow()

    leaks: dict[RowId, str] = {}
    for table, table_grains in closed.items():
        for rate in (LATE_30, LATE_90):
            cells_hidden = [cell for grain in table_grains if (cell := RowId(table, grain, rate)) in hidden]
            leaks |= {cell: ONE_VALUE for cell in cells_hidden if known.is_certain(cell)}
            for cell in cells_hidden:
                if not known.is_possible(cell, _number(private, cell)):
                    leaks[cell] = "the private tables disagree: the public counts do not allow this value"
            loans = sum(private[cell].loans_behind or 0 for cell in cells_hidden)
            if cells_hidden and known.is_certain((table, rate)) and (len(cells_hidden) < 2 or loans < min_loans):
                leaks.setdefault(min(cells_hidden), _small_rest(len(cells_hidden), loans))
    return leaks


# --- Losses ---


def _check_losses(private: Rows, hidden: set[RowId], min_loans: int) -> dict[RowId, str]:
    leaks = {}
    for equation in _equations(private):
        total = next(row_id for row_id, sign in equation.items() if sign == 1)
        parts = [row_id for row_id, sign in equation.items() if sign == -1 and row_id in hidden]
        if total.table != LOSS or total in hidden or not parts:
            continue
        loans = sum(private[row_id].loans_behind or 0 for row_id in parts)
        if len(parts) < 2 or loans < min_loans:
            leaks[min(parts)] = _small_rest(len(parts), loans)
    return leaks
