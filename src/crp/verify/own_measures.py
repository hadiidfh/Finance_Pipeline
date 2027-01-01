"""The seven agg_ tables, calculated a second time from the lines of the made-up files (check 5).

Written from the documents, in plain Python, without Spark and without reading src/crp/gold or sql/gold. A mistake in
the pipeline would have to be made here once more to stay hidden. Too slow for the real files.

Where the documents leave a choice, this module reads them so:
- A record without an exit code is active, also after an earlier exit record (build specification 9.2).
- The curve has a row for every segment and every age from 1 to the last age with a record in the vintage (O1).
- loans_below_age, late_entry_loans and unresolved_defaults count the loans of the row's segment. unresolved_defaults
  is a part of the numerator, so it grows with the age. age_complete looks at all loans of the vintage (TR-05).
- A calendar year of forbearance is a year in which the vintage has records. Before 2014 the denominator is 0, so the
  value is null.
- Groups without any loan have no row here. The comparison accepts them as rows with 0.
"""

import csv
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import NamedTuple

CREDIT_CODES = ("02", "03", "09")
SOLD_CODE = "15"
LOW_OBSERVATIONS = 100
ALL, UNKNOWN = 0, 7
GROUPS = range(8)

# Positions in a line, counted from 0.
_FICO, _FIRST_PAYMENT, _LTV, _STATE, _ORIG_LOAN_ID = 0, 1, 11, 16, 19
_LOAN_ID, _MONTH, _UPB, _STATUS, _EXIT, _LOSS, _REMOVAL_UPB, _PLAN = 0, 1, 2, 3, 8, 21, 26, 29

# The states in the order of their official numbers (FIPS), which are a part of the BLS series IDs.
_STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR "
    "PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
_NUMBERS_NOT_USED = (3, 7, 14, 43, 52)
STATE_NUMBERS = dict(zip(_STATES, (f"{n:02}" for n in range(1, 57) if n not in _NUMBERS_NOT_USED), strict=True))

Key = tuple  # the grain columns, then the measure
Measures = dict[Key, dict[str, object]]


def month(year: int, number: int) -> int:
    """Return a month as one number, so that a difference is a number of months."""
    return year * 12 + number - 1


def month_key(number: int) -> date:
    return date(number // 12, number % 12 + 1, 1)


COVID_PERIOD = range(month(2020, 3), month(2023, 10) + 1)
PLANS_START = month(2014, 1)


class Record(NamedTuple):
    month: int
    upb: Decimal
    status: str
    exit_code: str
    loss: Decimal | None
    removal_upb: Decimal | None
    plan: str

    @property
    def months_late(self) -> int | None:
        return int(self.status) if self.status.isdigit() else None


@dataclass
class Loan:
    vintage: int
    segment: int
    state: str
    first_payment: int
    records: list[Record]

    def age(self, at: int) -> int:
        return at - self.first_payment + 1

    @property
    def exit(self) -> Record | None:
        return next((record for record in reversed(self.records) if record.exit_code), None)

    @property
    def default(self) -> Record | None:
        """The first month that is 90 days late or a credit exit (BRL-01)."""
        return next((r for r in self.records if (r.months_late or 0) >= 3 or r.exit_code in CREDIT_CODES), None)

    @property
    def qualifying_loss(self) -> Decimal | None:
        found = self.exit
        return found.loss if found and found.exit_code in CREDIT_CODES else None

    @property
    def outcome(self) -> str:
        """What became of a default (BRL-16)."""
        if self.exit:
            if self.exit.exit_code in CREDIT_CODES:
                return "ended, loss not available" if self.exit.loss is None else "ended with a qualifying loss"
            return "sold (code 15)" if self.exit.exit_code == SOLD_CODE else "ended with another code"
        last = self.records[-1]
        if last.months_late is None:
            return f"unresolved: {last.status}"
        return "unresolved: still delinquent" if last.months_late else "recovered and still active"

    @property
    def forbearance_group(self) -> str:
        if self.default.month < PLANS_START:
            return "not available"
        return "during forbearance" if self.default.plan == "F" else "outside forbearance"


def measures_of(folder: Path, expected: dict, cut_off: date) -> dict[str, Measures]:
    """Return {table: {(grain, measure): columns}} for the files of tools/make_fixture.py."""
    loans = list(read_loans(folder, expected))
    return {
        "agg_delinquency_month": _delinquency(loans),
        "agg_default_curve": _curve(loans, month(cut_off.year, cut_off.month)),
        "agg_loss_segment": _losses(loans),
        "agg_exit": _exits(loans),
        "agg_default_outcome": _outcomes(loans),
        "agg_forbearance_year": _forbearance(loans),
        "agg_state_month": _states(loans, unemployment_of(folder), mortgage_rates_of(folder)),
    }


# ---- Reading ----


def read_loans(folder: Path, expected: dict) -> Iterator[Loan]:
    """Read the clean lines. Which lines go to quarantine is planned by hand in expected.json."""
    quarantined = {(row["source_file"], row["line_no"]) for row in expected["rows"] if row["quarantine"]}

    def lines(file: str) -> Iterator[list[str]]:
        text = (folder / file).read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            if (file, number) not in quarantined:
                yield line.split("|")

    for vintage in expected["vintages"]:
        records = defaultdict(list)
        for fields in lines(f"sample_perf_{vintage}.txt"):
            records[fields[_LOAN_ID]].append(_record(fields))
        for fields in lines(f"sample_orig_{vintage}.txt"):
            history = sorted(records[fields[_ORIG_LOAN_ID]], key=lambda record: record.month)
            yield Loan(int(vintage), segment(fields), fields[_STATE], _month(fields[_FIRST_PAYMENT]), history)


def _record(fields: list[str]) -> Record:
    def money(position: int) -> Decimal | None:
        return Decimal(fields[position]) if fields[position] else None

    return Record(
        _month(fields[_MONTH]),
        money(_UPB) or Decimal(0),
        fields[_STATUS],
        fields[_EXIT],
        money(_LOSS),
        money(_REMOVAL_UPB),
        fields[_PLAN],
    )


def _month(text: str) -> int:
    return month(int(text[:4]), int(text[4:]))


def segment(fields: list[str]) -> int:
    """Return the group of BRL-08."""
    fico, ltv = int(fields[_FICO]), int(fields[_LTV])
    if fico == 9999 or ltv == 999:
        return UNKNOWN
    return 1 + (fico >= 680) + (fico >= 740) + 3 * (ltv > 80)


def unemployment_of(folder: Path) -> dict[tuple[str, int], Decimal]:
    """Return the published percent by state number (two digits) and month."""
    found = {}
    for path in folder.glob("bls/*/part-*.json"):
        for series in json.loads(path.read_text(encoding="utf-8"))["Results"]["series"]:
            for row in series["data"]:
                if row["value"] != "-":
                    at = month(int(row["year"]), int(row["period"].removeprefix("M")))
                    found[series["seriesID"][5:7], at] = Decimal(row["value"])
    return found


def mortgage_rates_of(folder: Path) -> dict[int, Decimal]:
    """Return the average percent of the weeks of each calendar month."""
    weeks = defaultdict(list)
    with (folder / "weekly,_ending_thursday.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            day = date.fromisoformat(row["observation_date"])
            weeks[month(day.year, day.month)].append(Decimal(row["MORTGAGE30US"]))
    return {at: sum(rates) / len(rates) for at, rates in weeks.items()}


# ---- Measures ----


def _rounded(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), ROUND_HALF_UP)


def _measure(kind: str, numerator: object, denominator: object, loans: int, **more: object) -> dict[str, object]:
    return {
        "measure_type": kind,
        "numerator": numerator,
        "denominator": denominator,
        "loans_behind": loans,
        "value": _rounded(Decimal(numerator) / Decimal(denominator)) if denominator else None,
        "low_observations": kind in ("rate", "average", "severity") and loans < LOW_OBSERVATIONS,
        **more,
    }


def _count(loans: int, **more: object) -> dict[str, object]:
    return _measure("count", loans, 1, loans, **more)


def _by(loans: Iterable[Loan], key: Callable[[Loan], object]) -> dict[object, list[Loan]]:
    found = defaultdict(list)
    for loan in loans:
        found[key(loan)].append(loan)
    return found


def _active(loans: Iterable[Loan], key: Callable[[Loan], object]) -> dict[tuple, list[Record]]:
    found = defaultdict(list)
    for loan in loans:
        for record in loan.records:
            if not record.exit_code:
                found[key(loan), record.month].append(record)
    return found


def _loan_rate(numbered: list[Record], late: int) -> dict[str, object]:
    return _measure("rate", sum(r.months_late >= late for r in numbered), len(numbered), len(numbered))


def _delinquency(loans: list[Loan]) -> Measures:
    found = {}
    for (vintage, at), records in _active(loans, lambda loan: loan.vintage).items():
        numbered = [record for record in records if record.months_late is not None]
        balance = sum(record.upb for record in numbered)
        rows = {
            "active_loans": _count(len(records)),
            "active_balance": _measure("total", sum(record.upb for record in records), 1, len(records)),
            "loans_xx": _count(sum(record.status == "XX" for record in records)),
            "loans_ra": _count(sum(record.status == "RA" for record in records)),
        }
        for late, name in ((1, "rate_30_plus"), (3, "rate_90_plus")):
            dollars = sum(record.upb for record in numbered if record.months_late >= late)
            rows[f"{name}_loans"] = _loan_rate(numbered, late)
            rows[f"{name}_balance"] = _measure("rate", dollars, balance, len(numbered))
        found |= {(vintage, month_key(at), name): row for name, row in rows.items()}
    return found


def _curve(loans: list[Loan], cut_off: int) -> Measures:
    found = {}
    for vintage, members in _by(loans, lambda loan: loan.vintage).items():
        last_age = max(loan.age(loan.records[-1].month) for loan in members if loan.records)
        complete_age = min(loan.age(cut_off) for loan in members)
        for group in GROUPS:
            inside = [loan for loan in members if group in (ALL, loan.segment)]
            defaults = Counter(loan.age(loan.default.month) for loan in inside if loan.default)
            late_entries = sum(loan.records[0].month - loan.first_payment > 12 for loan in inside if loan.records)
            unresolved = Counter(
                loan.age(loan.default.month)
                for loan in inside
                if loan.default and loan.outcome.startswith("unresolved")
            )
            for age in range(1, last_age + 1):
                found[vintage, group, age, "cumulative_default_rate"] = _measure(
                    "rate",
                    _up_to(age, defaults),
                    len(inside),
                    len(inside),
                    age_complete=age <= complete_age,
                    loans_below_age=sum(loan.age(cut_off) < age for loan in inside),
                    late_entry_loans=late_entries,
                    unresolved_defaults=_up_to(age, unresolved),
                )
    return found


def _up_to(age: int, numbers: Counter) -> int:
    return sum(number for at, number in numbers.items() if at <= age)


def _losses(loans: list[Loan]) -> Measures:
    found = {}
    for vintage, members in _by(loans, lambda loan: loan.vintage).items():
        for group in GROUPS:
            exits = [loan.exit for loan in members if group in (ALL, loan.segment) and loan.exit]
            for loss_type, codes in (("main", CREDIT_CODES), ("code 15", (SOLD_CODE,))):
                ended = [record for record in exits if record.exit_code in codes]
                lost = [record for record in ended if record.loss is not None]
                total, balance = sum(r.loss for r in lost), sum(r.removal_upb for r in lost)
                rows = {"total_loss": _measure("total", total, 1, len(lost)), "loans_with_loss": _count(len(lost))}
                if loss_type == "main":
                    rows["average_loss"] = _measure("average", total, len(lost), len(lost))
                    rows["severity"] = _measure("severity", total, balance, len(lost))
                    rows["credit_exits_without_loss"] = _count(len(ended) - len(lost))
                found |= {(vintage, group, loss_type, name): row for name, row in rows.items()}
    return found


def _exits(loans: list[Loan]) -> Measures:
    codes = Counter((loan.vintage, loan.exit.exit_code if loan.exit else "not ended") for loan in loans)
    return {(*key, "loans"): _count(number) for key, number in codes.items()}


def _outcomes(loans: list[Loan]) -> Measures:
    defaults = [loan for loan in loans if loan.default]
    numbers = Counter((loan.vintage, loan.default.month // 12, loan.outcome) for loan in defaults)
    return {(*key, "defaults"): _count(number) for key, number in numbers.items()}


def _forbearance(loans: list[Loan]) -> Measures:
    found = {}
    defaults = [loan for loan in loans if loan.default]
    for key, members in _by(defaults, lambda x: (x.vintage, x.default.month // 12, x.forbearance_group)).items():
        losses = [loan.qualifying_loss for loan in members if loan.qualifying_loss is not None]
        found[*key, "defaults"] = _count(len(members))
        found[*key, "defaults_led_to_loss"] = _count(sum(loss > 0 for loss in losses))
        found[*key, "net_loss"] = _measure("total", sum(losses), 1, len(losses))

    for vintage, members in _by(loans, lambda loan: loan.vintage).items():
        for year in sorted({record.month // 12 for loan in members for record in loan.records}):
            months = [{r.month for r in loan.records if r.plan == "F" and r.month // 12 == year} for loan in members]
            numbers = {
                "loans_in_forbearance": sum(map(bool, months)),
                "loans_in_forbearance_covid_period": sum(any(at in COVID_PERIOD for at in own) for own in months),
            }
            available = year >= PLANS_START // 12
            place = (vintage, year, "in forbearance" if available else "not available")
            for name, number in numbers.items():
                found[*place, name] = _count(number) if available else _measure("count", 0, 0, 0)
    return found


def _states(loans: list[Loan], unemployment: dict, mortgage: dict) -> Measures:
    found = {}
    for (state, at), records in _active(loans, lambda loan: loan.state).items():
        numbered = [record for record in records if record.months_late is not None]
        percents = {
            "unemployment_rate": unemployment.get((STATE_NUMBERS.get(state), at)),
            "mortgage_rate": mortgage.get(at),
        }
        rows = {
            "active_loans": _count(len(records)),
            "rate_30_plus_loans": _loan_rate(numbered, 1),
            "rate_90_plus_loans": _loan_rate(numbered, 3),
        }
        for name, percent in percents.items():
            value = None if percent is None else _rounded(percent / 100)
            rows[name] = {"measure_type": "economic", "value": value, "low_observations": False}
        found |= {(state, month_key(at), name): row for name, row in rows.items()}
    return found
