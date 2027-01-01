"""Made-up agg_ rows for the tests of the public filter. No real data, no loan IDs."""

import random
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from crp.export.agg_rows import AggRow, RowId

LIMIT = 10
MONTH = date(2015, 5, 1)
SIX_PLACES = Decimal("0.000001")
CREDIT_EXITS = {"02", "03", "09"}
LOSS_MEASURES = ("total_loss", "average_loss", "severity")


def row(table: str, grain: tuple, measure: str, kind: str, top: object, bottom: object, loans: int) -> AggRow:
    numerator, denominator = Decimal(top), Decimal(bottom)
    value = (numerator / denominator).quantize(SIX_PLACES) if denominator else None
    return AggRow(table, grain, measure, kind, numerator, denominator, loans, value)


def count(table: str, grain: tuple, measure: str, number: int) -> AggRow:
    return row(table, grain, measure, "count", number, 1, number)


def publish(rows: Iterable[AggRow], hidden: set[RowId]) -> list[AggRow]:
    """What the SQL of the pub_ tables does."""
    public = []
    for item in rows:
        if item.row_id in hidden:
            item = item._replace(numerator=None, denominator=None, loans_behind=None, value=None, is_hidden=True)
        elif item.measure.endswith("_balance") and item.measure_type == "rate":
            item = item._replace(numerator=None, denominator=None)
        public.append(item)
    return public


def curve(vintage: int, groups: dict[int, tuple[int, list[int]]]) -> list[AggRow]:
    """groups: segment -> (loans, defaults up to each age). Adds All and the default counts of year 2015."""
    ages = range(len(next(iter(groups.values()))[1]))
    totals = [sum(defaults[age] for _, defaults in groups.values()) for age in ages]
    everybody = {0: (sum(loans for loans, _ in groups.values()), totals), **groups}
    rows = [
        row(
            "agg_default_curve", (vintage, segment, age), "cumulative_default_rate", "rate", defaults[age], loans, loans
        )
        for segment, (loans, defaults) in everybody.items()
        for age in ages
    ]
    return [*rows, count("agg_default_outcome", (vintage, 2015, "recovered and still active"), "defaults", totals[-1])]


def loss_cell(vintage: int, segment: int, loss_type: str, loss: int, loans: int, no_loss: int = 0) -> list[AggRow]:
    grain = (vintage, segment, loss_type)
    rows = [
        row("agg_loss_segment", grain, "total_loss", "total", loss, 1, loans),
        count("agg_loss_segment", grain, "loans_with_loss", loans),
    ]
    if loss_type == "main":
        rows += [
            row("agg_loss_segment", grain, "average_loss", "average", loss, loans, loans),
            row("agg_loss_segment", grain, "severity", "severity", loss, 1000 * loans, loans),
            count("agg_loss_segment", grain, "credit_exits_without_loss", no_loss),
        ]
    return rows


def net_loss(vintage: int, year: int, group: str, loss: int, loans: int) -> AggRow:
    return row("agg_forbearance_year", (vintage, year, group), "net_loss", "total", loss, 1, loans)


def late_rates(table: str, key: object, month: date, loans: int, late_30: int, late_90: int) -> list[AggRow]:
    return [
        row(table, (key, month), "rate_30_plus_loans", "rate", late_30, loans, loans),
        row(table, (key, month), "rate_90_plus_loans", "rate", late_90, loans, loans),
    ]


def in_month(rows: Iterable[AggRow], month: date) -> list[AggRow]:
    """The same numbers in another month. Rows that belong to no month are left out."""
    return [item._replace(grain=(item.grain[0], month)) for item in rows if item.grain[1] == MONTH]


def state(key: str, loans: int, late_30: int, late_90: int) -> list[AggRow]:
    return late_rates("agg_state_month", key, MONTH, loans, late_30, late_90)


def vintage_month(vintage: int, loans: int, late_30: int, late_90: int, defaults: int | None = None) -> list[AggRow]:
    """One vintage in one month, with its balance rates. defaults: those of the same year, as many as fit by default."""
    grain = (vintage, MONTH)
    table = "agg_delinquency_month"
    return [
        count(table, grain, "active_loans", loans),
        row(table, grain, "active_balance", "total", 1000 * loans, 1, loans),
        *late_rates(table, vintage, MONTH, loans, late_30, late_90),
        row(table, grain, "rate_30_plus_balance", "rate", 1000 * late_30, 1000 * loans, loans),
        row(table, grain, "rate_90_plus_balance", "rate", 1000 * late_90, 1000 * loans, loans),
        count(
            "agg_default_outcome",
            (vintage, 2015, "recovered and still active"),
            "defaults",
            loans if defaults is None else defaults,
        ),
    ]


class Loan(NamedTuple):
    vintage: int
    segment: int
    state: str
    first_month: int
    statuses: tuple[int, ...]
    exit_code: str | None
    loss: int | None


class Shape(NamedTuple):
    """How random loans look. A small world finds the edge cases, a mixed one looks more like real data."""

    vintages: int
    segments: int
    states: int
    months: int
    loans: tuple[int, int]
    late: float


def random_loans(rng: random.Random, shape: Shape) -> list[Loan]:
    loans = []
    segment_weights = [rng.choice((1, 3, 10)) for _ in range(shape.segments)]
    state_weights = [rng.choice((1, 3, 10)) for _ in range(shape.states)]
    for vintage in range(2007, 2007 + shape.vintages):
        for _ in range(rng.randint(*shape.loans)):
            statuses = [0]
            first = rng.randrange(min(2, shape.months))
            while first + len(statuses) < shape.months and rng.random() > 0.05:
                step = rng.random()
                statuses.append(statuses[-1] + 1 if step < shape.late else 0 if step > 0.8 else statuses[-1])
            ended = first + len(statuses) < shape.months
            loans.append(
                Loan(
                    vintage,
                    rng.choices(range(1, shape.segments + 1), segment_weights)[0],
                    rng.choices([f"S{n}" for n in range(shape.states)], state_weights)[0],
                    first,
                    tuple(statuses),
                    rng.choice(("01", "02", "03", "09", "15")) if ended else None,
                    rng.choice((None, 0, -500, 700, 900, 1200)) if ended else None,
                )
            )
    return loans


def _month(index: int) -> date:
    # Three months per year, so that small worlds have several default years.
    return date(2007 + index // 3, 1 + index % 3, 1)


def _default_age(loan: Loan) -> int | None:
    late = next((age for age, status in enumerate(loan.statuses) if status >= 3), None)
    return len(loan.statuses) if late is None and loan.exit_code in CREDIT_EXITS else late


def _outcome(loan: Loan) -> str:
    if loan.exit_code == "15":
        return "sold (code 15)"
    if loan.exit_code in CREDIT_EXITS:
        return "ended, loss not available" if loan.loss is None else "ended with a qualifying loss"
    if loan.exit_code:
        return "ended with another code"
    return "unresolved: still delinquent" if loan.statuses[-1] else "recovered and still active"


def aggregate(loans: list[Loan]) -> list[AggRow]:
    """The seven agg_ tables of made-up loans, calculated loan by loan."""
    return [*_curve_rows(loans), *_loss_rows(loans), *_month_rows(loans), *_count_rows(loans)]


def _curve_rows(loans: list[Loan]) -> list[AggRow]:
    rows = []
    for vintage in sorted({loan.vintage for loan in loans}):
        members = [loan for loan in loans if loan.vintage == vintage]
        last_age = max(len(loan.statuses) - (loan.exit_code is None) for loan in members)
        for segment in range(8):
            group = [loan for loan in members if segment in (0, loan.segment)]
            ages = [_default_age(loan) for loan in group]
            for age in range(last_age + 1):
                defaults = sum(1 for default in ages if default is not None and default <= age)
                grain = (vintage, segment, age)
                rows.append(
                    row("agg_default_curve", grain, "cumulative_default_rate", "rate", defaults, len(group), len(group))
                )
    return rows


def _loss_rows(loans: list[Loan]) -> list[AggRow]:
    rows = []
    for vintage in sorted({loan.vintage for loan in loans}):
        for segment in range(8):
            group = [loan for loan in loans if loan.vintage == vintage and segment in (0, loan.segment)]
            for loss_type, codes in (("main", CREDIT_EXITS), ("code 15", {"15"})):
                ended = [loan for loan in group if loan.exit_code in codes]
                losses = [loan.loss for loan in ended if loan.loss is not None]
                rows += loss_cell(vintage, segment, loss_type, sum(losses), len(losses), len(ended) - len(losses))
        years: dict[tuple, list[int]] = defaultdict(list)
        for loan in loans:
            if loan.vintage == vintage and loan.exit_code in CREDIT_EXITS and loan.loss is not None:
                default = loan.first_month + (_default_age(loan) or 0)
                group_name = ("during forbearance", "outside forbearance")[default % 2]
                years[_month(default).year, group_name].append(loan.loss)
        rows += [net_loss(vintage, *key, sum(losses), len(losses)) for key, losses in years.items()]
    return rows


def _month_rows(loans: list[Loan]) -> list[AggRow]:
    active: dict[tuple, list[int]] = defaultdict(list)
    for loan in loans:
        for age, status in enumerate(loan.statuses):
            month = _month(loan.first_month + age)
            active["agg_state_month", loan.state, month].append(status)
            active["agg_delinquency_month", loan.vintage, month].append(status)
    rows = []
    for (table, key, month), statuses in active.items():
        late_30, late_90 = sum(1 for s in statuses if s >= 1), sum(1 for s in statuses if s >= 3)
        rows += late_rates(table, key, month, len(statuses), late_30, late_90)
        rows.append(count(table, (key, month), "active_loans", len(statuses)))
        if table == "agg_delinquency_month":
            grain, size = (key, month), len(statuses)
            rows.append(row(table, grain, "active_balance", "total", 1000 * size, 1, size))
            rows.append(row(table, grain, "rate_30_plus_balance", "rate", 1000 * late_30, 1000 * size, size))
            rows.append(row(table, grain, "rate_90_plus_balance", "rate", 1000 * late_90, 1000 * size, size))
    return rows


def _count_rows(loans: list[Loan]) -> list[AggRow]:
    exits = Counter((loan.vintage, loan.exit_code or "not ended") for loan in loans)
    outcomes: Counter = Counter()
    for loan in loans:
        age = _default_age(loan)
        if age is not None:
            outcomes[loan.vintage, _month(loan.first_month + age).year, _outcome(loan)] += 1
    rows = [count("agg_exit", grain, "loans", number) for grain, number in exits.items()]
    return rows + [count("agg_default_outcome", grain, "defaults", number) for grain, number in outcomes.items()]


def real_size_rows(rng: random.Random) -> list[AggRow]:
    """As many rows as the real release: 3 vintages, 8 segments, 54 states, 234 months. The numbers are made up."""
    first_months = {2007: 0, 2015: 96, 2020: 156}
    states = {f"{chr(65 + n // 26)}{chr(65 + n % 26)}": 1 + n * n for n in range(54)}
    share = 50_000 / sum(states.values())
    rows: list[AggRow] = []
    for vintage in first_months:
        groups = {}
        for segment, loans in enumerate((9_000, 14_000, 15_000, 3_000, 5_000, 3_994, 6), start=1):
            defaults, curve_values = 0, []
            for age in range(234):
                defaults = min(loans, defaults + (rng.randrange(1 + loans // 1500) if age > 3 else 0))
                curve_values.append(max(defaults, 2) if loans == 6 and age > 60 else defaults)
            groups[segment] = (loans, curve_values)
        vintage_rows = curve(vintage, groups)
        total = vintage_rows.pop().numerator
        rows += vintage_rows
        rows.append(count("agg_default_outcome", (vintage, vintage, "recovered and still active"), "defaults", total))
        for segment in range(8):
            for loss_type in ("main", "code 15"):
                # The 6 loans of segment 7 have no loss, so 6 cells of 7 loans make the total.
                loans = 42 if segment == 0 else 7 if segment < 7 else 0
                rows += loss_cell(vintage, segment, loss_type, 100 * loans, loans)
        rows += [net_loss(vintage, vintage + year, "outside forbearance", 700, 7) for year in range(6)]

    for index in range(234):
        month = date(2007 + index // 12, 1 + index % 12, 1)
        by_vintage: dict[int, Counter] = {}
        by_state: dict[str, Counter] = {name: Counter() for name in states}
        for vintage, first in first_months.items():
            if index < first:
                continue
            still_active = min(1.0, 0.0002 * 9 ** (index - first)) * 0.99 ** (index - first)
            by_vintage[vintage] = Counter()
            for name, weight in states.items():
                loans = round(weight * share * still_active)
                late_30 = sum(rng.random() < 0.05 for _ in range(loans)) if loans < 50 else rng.randint(0, loans // 10)
                counts = Counter(loans=loans, late_30=late_30, late_90=rng.randint(0, late_30 // 2))
                by_vintage[vintage] += counts
                by_state[name] += counts
        for table, cells in (("agg_state_month", by_state), ("agg_delinquency_month", by_vintage)):
            for key, numbers in cells.items():
                loans, late_30, late_90 = numbers["loans"], numbers["late_30"], numbers["late_90"]
                rows.append(count(table, (key, month), "active_loans", loans))
                rows += late_rates(table, key, month, loans, late_30, late_90)
                if table == "agg_state_month":
                    rows.append(row(table, (key, month), "unemployment_rate", "economic", 5, 100, 0))
                    rows.append(row(table, (key, month), "mortgage_rate", "economic", 6, 100, 0))
                    continue
                rows.append(row(table, (key, month), "active_balance", "total", 1000 * loans, 1, loans))
                for measure, late in (("rate_30_plus_balance", late_30), ("rate_90_plus_balance", late_90)):
                    rows.append(row(table, (key, month), measure, "rate", 1000 * late, 1000 * loans, loans))
    return rows
