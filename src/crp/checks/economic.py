"""Checks of the economic data in Silver: gaps are listed, never filled (AC-35, AC-37)."""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from itertools import pairwise

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from crp.bronze.bls_responses import state_series
from crp.checks.check import BLOCK, WARN, Check
from crp.common.context import Context
from crp.silver.economic_tables import MORTGAGE_RATE as MORTGAGE_TABLE
from crp.silver.economic_tables import UNEMPLOYMENT as UNEMPLOYMENT_TABLE

_BLS_RULE, _FRED_RULE = "AC-35, IR-02", "AC-37, IR-03"
_MOST_NAMES = 12
# Two weekly values are 7 days apart, or a little more when a holiday moves one of them.
_MOST_DAYS_BETWEEN_WEEKS = 10


def economic_checks(ctx: Context) -> list[Check]:
    unemployment = ctx.tables.read(UNEMPLOYMENT_TABLE)
    mortgage = ctx.tables.read(MORTGAGE_TABLE)
    return [
        _one_row_per_key("dq_unemployment_unique", _BLS_RULE, UNEMPLOYMENT_TABLE, unemployment, "state_code", "month"),
        _all_converted(
            "dq_unemployment_values", _BLS_RULE, UNEMPLOYMENT_TABLE, unemployment, "unemployment_rate", "month"
        ),
        *_unemployment_coverage(ctx, unemployment),
        _one_row_per_key("dq_mortgage_rate_unique", _FRED_RULE, MORTGAGE_TABLE, mortgage, "week_date"),
        _all_converted("dq_mortgage_rate_values", _FRED_RULE, MORTGAGE_TABLE, mortgage, "mortgage_rate", "week_date"),
        *_mortgage_rate_coverage(ctx, mortgage),
    ]


def _one_row_per_key(name: str, rule: str, table: str, rows: DataFrame, *key: str) -> Check:
    repeated = [row.asDict() for row in rows.groupBy(*key).count().where("count > 1").orderBy(*key).collect()]
    checked = rows.count()
    places = [" ".join(str(row[column]) for column in key) for row in repeated]
    detail = f"{checked} rows, {len(repeated)} times more than one row for the same {' and '.join(key)}"
    if repeated:
        detail += f": {_names(places)}"
    # An empty table proves nothing.
    passed = checked > 0 and not repeated
    return Check(name, rule, BLOCK, passed, detail, table, failed=len(repeated), checked=checked)


def _all_converted(name: str, rule: str, table: str, rows: DataFrame, rate: str, day: str) -> Check:
    """Null without a reason is a text that could not be converted. A rate in percent lies between 0 and 100."""
    is_place_unknown = F.col(day).isNull()
    if "state_code" in rows.columns:
        is_place_unknown |= F.col("state_code").isNull()
    is_wrong = (
        is_place_unknown
        | (F.col(rate).isNull() & F.col("missing_reason").isNull())
        | F.coalesce(~F.col(rate).between(0, 100), F.lit(False))
    )
    wrong = dict(rows.where(is_wrong).groupBy("source_file").count().collect())
    checked, failed = rows.count(), sum(wrong.values())
    detail = f"{checked} rows, {failed} with a date, state or rate (0 to 100) that cannot be read"
    if wrong:
        detail += f", in {_names(sorted(wrong))}"
    return Check(name, rule, BLOCK, checked > 0 and not wrong, detail, table, failed=failed, checked=checked)


def _unemployment_coverage(ctx: Context, rows: DataFrame) -> list[Check]:
    known = {
        (row["state_code"], row["month"]): row["has_rate"]
        for row in rows.withColumn("has_rate", F.col("unemployment_rate").isNotNull()).collect()
    }
    expected = set(state_series().values())
    received = expected & {state for state, _ in known}
    absent = sorted(expected - received)
    detail = f"{len(received)} of {len(expected)} series have data (no series is used for GU, PR and VI)"
    if absent:
        detail += f", missing: {_names(absent)}"
    series = Check(
        "dq_unemployment_series",
        _BLS_RULE,
        BLOCK,
        not absent,
        detail,
        UNEMPLOYMENT_TABLE,
        failed=len(absent),
        checked=len(expected),
    )

    # A state without any row is named above, not once more for every month.
    months = list(_months(date(ctx.settings.bls.first_year, 1, 1), ctx.settings.data_cut_off))
    gaps: dict[date, list[str]] = defaultdict(list)
    for month in months:
        gaps[month] = [state for state in sorted(received) if not known.get((state, month))]
    listed = [
        f"{month:%Y-%m} ({'all states' if len(states) == len(received) else _names(states)})"
        for month, states in gaps.items()
        if states
    ]
    failed = sum(len(states) for states in gaps.values())
    # Spark writes the time in UTC. Python would show it in the time zone of the machine.
    retrieved_at = rows.agg(F.date_format(F.max("retrieved_at"), "yyyy-MM-dd HH:mm:ss")).first()[0]
    detail = (
        f"months {months[0]:%Y-%m} to {months[-1]:%Y-%m}, retrieved {retrieved_at} UTC: "
        f"{failed} state-months without a rate"
    )
    if listed:
        detail += f" in {_names(listed)}"
    checked = len(received) * len(months)
    coverage = Check(
        "dq_unemployment_months",
        _BLS_RULE,
        WARN,
        checked > 0 and not failed,
        detail,
        UNEMPLOYMENT_TABLE,
        failed=failed,
        checked=checked,
    )
    return [series, coverage]


def _mortgage_rate_coverage(ctx: Context, rows: DataFrame) -> list[Check]:
    first, last = date(min(ctx.settings.vintages), 1, 1), ctx.settings.data_cut_off
    in_period = rows.where(F.col("week_date").between(first, last))
    weeks = dict(in_period.select("week_date", F.col("mortgage_rate").isNotNull()).collect())
    with_rate = sorted(week for week, has_rate in weeks.items() if has_rate)
    months = list(_months(first, last))
    covered = {week.replace(day=1) for week in with_rate}
    absent = [f"{month:%Y-%m}" for month in months if month not in covered]
    span = f"{len(with_rate)} weeks with a rate"
    if with_rate:
        span += f" from {with_rate[0]} to {with_rate[-1]}"
    detail = f"{span}, {len(absent)} of {len(months)} months without a rate"
    if absent:
        detail += f": {_names(absent)}"
    month_check = Check(
        "dq_mortgage_rate_months",
        _FRED_RULE,
        WARN,
        not absent,
        detail,
        MORTGAGE_TABLE,
        failed=len(absent),
        checked=len(months),
    )

    empty = [f"{week} (no value)" for week, has_rate in sorted(weeks.items()) if not has_rate]
    all_weeks = sorted(weeks)
    skipped = [
        f"between {earlier} and {later}"
        for earlier, later in pairwise(all_weeks)
        if later - earlier > timedelta(days=_MOST_DAYS_BETWEEN_WEEKS)
    ]
    detail = f"{len(weeks)} weeks, {len(empty)} without a value, {len(skipped)} places where weeks are absent"
    if empty or skipped:
        detail += f": {_names([*empty, *skipped])}"
    week_check = Check(
        "dq_mortgage_rate_weeks",
        _FRED_RULE,
        WARN,
        bool(weeks) and not empty and not skipped,
        detail,
        MORTGAGE_TABLE,
        failed=len(empty) + len(skipped),
        checked=len(weeks),
    )
    return [month_check, week_check]


def _months(first: date, last: date) -> Iterator[date]:
    """Give the first day of every month from first to last."""
    for number in range(first.year * 12 + first.month - 1, last.year * 12 + last.month):
        yield date(number // 12, number % 12 + 1, 1)


def _names(names: Iterable[str]) -> str:
    """List the names. A long list ends with the number of names that are left out."""
    names = list(names)
    more = f" and {len(names) - _MOST_NAMES} more" if len(names) > _MOST_NAMES else ""
    return ", ".join(names[:_MOST_NAMES]) + more
