"""Check 4: a second run, and a file that is sent twice, change nothing."""

from collections import Counter
from collections.abc import Iterator
from datetime import datetime

from crp.verify.outcome import Part, compared, expect, not_built
from crp.verify.scenario import Scenario

# These columns say which run wrote the row. The time of the saved BLS response is content and must stay the same.
_RUN_COLUMNS = {"run_id", "loaded_by_run_id"}
_CONTENT_TIMES = {"retrieved_at"}


def check(scenario: Scenario) -> Iterator[Part]:
    lines, sent = scenario.messages_of_first_run, scenario.messages_of_second_run
    what = f"every line was sent at least twice before the second load: {sent:,} messages for {lines:,} lines"
    yield expect(what, sent >= 2 * lines > 0, "too few messages")
    scenario.need("second")
    first = [name for name in scenario.table_names("first", "") if not name.startswith("ops.")]
    second = [name for name in scenario.table_names("second", "") if not name.startswith("ops.")]
    yield expect(f"the same {len(first)} tables exist", first == second, f"{len(second)} tables after the second run")
    for name in first:
        yield compare_content(name, scenario.table("first", name), scenario.table("second", name))
    if scenario.can_run("build-measures"):
        for name in scenario.table_names("measures", "gold.agg_"):
            part = f"{name} after --mode measures-only"
            yield compare_content(part, scenario.table("second", name), scenario.table("measures", name))
    else:
        yield not_built("measures after --mode measures-only", ["build-measures"])


def compare_content(name: str, before: list[dict], after: list[dict]) -> Part:
    """Compare two tables as sets of rows with their number of copies. The order of rows has no meaning."""
    old, new = _contents(before), _contents(after)
    lost, added = (old - new).total(), (new - old).total()
    differences = []
    if lost or added or len(before) != len(after):
        columns = _changed_columns(old - new, new - old)
        differences = [
            f"{len(before):,} rows before and {len(after):,} after; {lost:,} rows are gone, {added:,} are new{columns}"
        ]
    return compared(f"{name}: rows with the same content", len(before), differences)


def _contents(rows: list[dict]) -> Counter:
    times = {column for row in rows for column, value in row.items() if isinstance(value, datetime)} - _CONTENT_TIMES
    left_out = times | _RUN_COLUMNS
    return Counter(
        tuple(sorted((column, _hashable(value)) for column, value in row.items() if column not in left_out))
        for row in rows
    )


def _hashable(value: object) -> object:
    return tuple(value) if isinstance(value, list) else value


def _changed_columns(lost: Counter, added: Counter) -> str:
    """Name the columns that differ if every lost row has a new row that differs in few columns."""
    if not lost or len(lost) != len(added):
        return ""
    names = Counter()
    for before, after in zip(sorted(lost, key=repr), sorted(added, key=repr), strict=True):
        names.update(name for name, _ in set(before) ^ set(after))
    return f". Columns that differ: {', '.join(name for name, _ in names.most_common(5))}"
