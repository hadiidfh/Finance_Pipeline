"""Check 7: the public version hides small groups, gives nothing away, and leaves the private version alone."""

import re
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from crp.verify.check_rules import compare_examples
from crp.verify.outcome import Part, compared, failed, not_built
from crp.verify.public_relations import GRAINS, LOAN_RATES, MIN_LOANS, cells_of, leaks_of, without_early_months
from crp.verify.scenario import Scenario
from crp.verify.stored_tables import commit_times

PUBLIC_STEPS = ("build-public", "export")
_PRIVATE = ("bronze.", "silver.", "gold.dim_", "gold.fact_", "gold.agg_")
SMALL_VALUES_HIDDEN = ("rate", "total", "average", "severity")
_VALUES = ("numerator", "denominator", "loans_behind", "value")
_BALANCE_RATES = {"rate_30_plus_balance": "rate_30_plus_loans", "rate_90_plus_balance": "rate_90_plus_loans"}
_DIMENSIONS = {"dim_segment", "dim_month", "dim_state", "dim_exit_code"}
PUBLIC_TABLES = {f"pub_{name}" for name in GRAINS} | _DIMENSIONS | {"run_info"}
_LOAN_ID = re.compile(r"[A-Z]\d{2}Q\d\d{7}")


def check(scenario: Scenario) -> Iterator[Part]:
    if scenario.can_run("build-public"):
        examples = [e for e in scenario.data.expected["examples"] if e["table"].startswith("gold.pub_")]
        yield compare_examples("examples of small and large groups", scenario, examples)
        private = without_early_months({name: scenario.table("second", f"gold.agg_{name}") for name in GRAINS})
        public = {name: scenario.table("second", f"gold.pub_{name}") for name in GRAINS}
        yield compare_public(private, public)
        cells = cells_of(private, public)
        hidden = sum(facts.hidden for facts in cells.values())
        yield compared(f"{hidden:,} hidden values, none can be derived; cells", len(cells), leaks_of(cells))
        yield private_unchanged(scenario)
    else:
        yield not_built("hidden values", ["build-public"])
    if scenario.can_run("export"):
        yield check_export(scenario.areas["main"].settings.folders.export)
    else:
        yield not_built("public export", ["export"])


def compare_public(private: dict[str, list[dict]], public: dict[str, list[dict]]) -> Part:
    """Every public row is the private row, or it is hidden and empty. Every small group is hidden."""
    total, differences = 0, []
    for name, grain in GRAINS.items():
        key = (*grain, "measure")
        shown = {tuple(row[column] for column in key): row for row in public[name]}
        if len(shown) != len(public[name]) or len(public[name]) != len(private[name]):
            differences.append(f"pub_{name}: {len(public[name]):,} rows, the private table has {len(private[name]):,}")
        loan_rates = _loan_rates(private[name])
        for row in private[name]:
            total += 1
            place = f"pub_{name} {', '.join(str(row[column]) for column in key)}"
            found = shown.get(tuple(row[column] for column in key))
            problem = "the row is missing" if found is None else _problem(row, found, shown, key, loan_rates)
            if problem:
                differences.append(f"{place}: {problem}")
    return compared("public rows equal to the private row, or hidden and empty", total, differences)


def _problem(row: dict, found: dict, shown: dict, key: tuple[str, ...], loan_rates: dict) -> str | None:
    small = row["measure_type"] in SMALL_VALUES_HIDDEN and 0 < row["loans_behind"] < MIN_LOANS
    if found["is_hidden"]:
        if row["measure_type"] not in SMALL_VALUES_HIDDEN:
            return "a count or an economic value is hidden"
        return None if all(found[column] is None for column in _VALUES) else "hidden, but not empty"
    if small:
        return f"shown, but it comes from fewer than {MIN_LOANS} loans"
    if row["measure"] in _BALANCE_RATES:
        return _balance_problem(row, found, shown, key, loan_rates)
    return None if all(found[column] == row[column] for column in _VALUES) else "differs from the private value"


def _balance_problem(row: dict, found: dict, shown: dict, key: tuple[str, ...], loan_rates: dict) -> str | None:
    """A shown balance rate times the shown balance gives dollars. They must come from no loan or from ten or more."""
    if found["numerator"] is not None or found["denominator"] is not None:
        return "the dollars of a balance rate are shown"
    if found["value"] != row["value"]:
        return "differs from the private value"
    month = tuple(row[column] for column in key[:-1])
    if shown[(*month, _BALANCE_RATES[row["measure"]])]["is_hidden"]:
        return "shown, although the loan rate is hidden"
    counts = loan_rates[month]
    borders = {0, row["loans_behind"]}
    borders |= {
        int(counts[loan_rate])
        for balance_rate, loan_rate in _BALANCE_RATES.items()
        if not shown[(*month, balance_rate)]["is_hidden"]
    }
    ordered = sorted(borders)
    small = any(0 < high - low < MIN_LOANS for low, high in pairwise(ordered))
    return f"the shown balance rates separate fewer than {MIN_LOANS} loans" if small else None


def _loan_rates(rows: list[dict]) -> dict[tuple, dict[str, object]]:
    """Return the late loans of every vintage and month."""
    found: dict[tuple, dict[str, object]] = defaultdict(dict)
    for row in rows:
        if row["measure"] in LOAN_RATES and "vintage" in row:
            found[row["vintage"], row["month_key"]][row["measure"]] = row["numerator"]
    return found


def private_unchanged(scenario: Scenario) -> Part:
    """No private table was written while build-public and export ran, in the last run that contains them."""
    area, versions = scenario.stages["measures"]
    steps = [
        (_utc(row["started_at"]), _utc(row["finished_at"]))
        for row in scenario.table("measures", "ops.run_log")
        if row["run_id"] == "verify-measures" and row["task"] in PUBLIC_STEPS
    ]
    commits = {
        name: commit_times(area.storage, name, version)
        for name, version in versions.items()
        if name.startswith(_PRIVATE)
    }
    return compare_commits(steps, commits)


def compare_commits(steps: list[tuple[datetime, datetime]], commits: dict[str, list[datetime]]) -> Part:
    what = "private tables without a commit while build-public and export ran"
    if not steps:
        return failed(what, "ops.run_log does not name these steps")
    changed = [
        name
        for name, times in sorted(commits.items())
        if any(start <= at <= end for at in times for start, end in steps)
    ]
    return compared(what, len(commits), [f"{name}: was written" for name in changed])


def _utc(at: datetime) -> datetime:
    """Parquet files of Spark hold UTC, sometimes without saying so."""
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def check_export(folder: Path) -> Part:
    """The public folder holds only public tables, without any loan."""
    files = sorted((folder / "public").rglob("*.parquet"))
    differences = []
    for path in files:
        place = str(path.relative_to(folder))
        parts = path.relative_to(folder).with_suffix("").parts
        if not PUBLIC_TABLES & set(parts):
            differences.append(f"{place}: this table is not in the public list")
        table = pq.read_table(path)
        columns = [name for name in table.column_names if name in ("loan_id", "loan_key", "record_key", "raw_line")]
        if columns:
            differences.append(f"{place}: has the column {', '.join(columns)}")
        texts = (column for column in table.columns if pa.types.is_string(column.type))
        if any(_LOAN_ID.search(text or "") for column in texts for text in column.to_pylist()):
            differences.append(f"{place}: holds text in the form of a loan ID")
    return compared("files in the public export without loans", len(files), differences)
