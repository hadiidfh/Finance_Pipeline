"""Check 5: the worked examples return the documented values, and a separate program finds the same delinquency."""

import json
import subprocess
import sys
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation

from crp.common.settings import REPOSITORY
from crp.verify.outcome import Part, compared, failed, not_built
from crp.verify.own_measures import Measures, measures_of
from crp.verify.public_relations import GRAINS
from crp.verify.scenario import Scenario

# One month per vintage without quarantined rows, because recalculate.py reads the raw file (AC-01).
RECALCULATED_MONTHS = {2007: "200802", 2015: "201606", 2020: "202103"}
_STEPS_BY_TABLE = {
    "silver.": "build-silver",
    "gold.dim_": "build-dimensions",
    "gold.fact_": "build-facts",
    "gold.agg_": "build-measures",
}
_COMPARED = ("measure_type", "numerator", "denominator", "loans_behind", "value")


def check(scenario: Scenario) -> Iterator[Part]:
    for start, step in _STEPS_BY_TABLE.items():
        examples = [example for example in scenario.data.expected["examples"] if example["table"].startswith(start)]
        if scenario.can_run(step):
            yield compare_examples(f"examples in {start}*", scenario, examples)
        else:
            yield not_built(f"{len(examples)} examples in {start}*", [step])
    if scenario.can_run("build-measures"):
        settings = scenario.areas["main"].settings
        for name, own in measures_of(scenario.data.folder, scenario.data.expected, settings.data_cut_off).items():
            yield compare_measures(name, own, scenario.table("second", f"gold.{name}"))
        for vintage, month in RECALCULATED_MONTHS.items():
            yield _recalculate(scenario, vintage, month)
    else:
        yield not_built("every measure calculated a second time", ["build-measures"])


def compare_examples(what: str, scenario: Scenario, examples: list[dict]) -> Part:
    tables = {name: scenario.table("second", name) for name in {example["table"] for example in examples}}
    loan_keys = {}
    if any(name.startswith("gold.fact_") for name in tables):
        loan_keys = {row["loan_id"]: row["loan_key"] for row in scenario.table("second", "gold.dim_loan")}
    differences = [
        difference
        for example in examples
        for difference in differences_of(example, tables[example["table"]], loan_keys)
    ]
    return compared(what, len(examples), differences)


def differences_of(example: dict, rows: list[dict], loan_keys: dict[str, int]) -> list[str]:
    """Return what is wrong with one example. Exactly one row must match its `where`."""
    where = dict(example["where"])
    # Never part of a message: the loan ID. The text of the example names the case.
    loan_id = where.pop("loan_id", None)
    shown = ", ".join(f"{name} {value}" for name, value in where.items())
    name = f"{example['rule']}, {example['what']}: {example['table']}" + (f" where {shown}" if shown else "")
    if loan_id is not None:
        by_id = bool(rows) and "loan_id" in rows[0]
        if not by_id and loan_id not in loan_keys:
            return [f"{name}: the loan is not in gold.dim_loan"]
        where |= {"loan_id": loan_id} if by_id else {"loan_key": loan_keys[loan_id]}
    needed = where.keys() | example["expect"].keys()
    if rows and (absent := sorted(needed - rows[0].keys())):
        return [f"{name}: the table has no column {', '.join(absent)}"]
    found = [row for row in rows if all(is_same(value, row[column]) for column, value in where.items())]
    if len(found) != 1:
        return [f"{name}: {len(found)} rows, expected 1"]
    return [
        f"{name}: {column} is {found[0][column]}, expected {value}"
        for column, value in example["expect"].items()
        if not is_same(value, found[0][column])
    ]


def is_same(expected: object, found: object) -> bool:
    """Compare a value of expected.json with a stored value. Numbers are compared exactly, as decimals."""
    if expected is None or found is None or isinstance(expected, bool) or isinstance(found, bool):
        return expected is found
    if isinstance(found, date):
        return found.isoformat() == expected
    if isinstance(found, Decimal | int):
        try:
            return Decimal(str(expected)) == found
        except InvalidOperation:
            return False
    return expected == found


def compare_measures(name: str, own: Measures, rows: list[dict]) -> Part:
    """Compare every stored row of one agg_ table with this tool's own calculation."""
    grain = (*GRAINS[name.removeprefix("agg_")], "measure")
    stored = {tuple(row[column] for column in grain): row for row in rows}
    differences = [f"{len(rows) - len(stored):,} rows repeat a grain"] if len(stored) != len(rows) else []
    # A table may list groups without any loan, as long as it says 0.
    empty = {key for key in stored.keys() - own.keys() if stored[key]["numerator"] == stored[key]["loans_behind"] == 0}
    for key in sorted((own.keys() | stored.keys()) - empty, key=str):
        place = f"{name} {', '.join(map(str, key))}"
        if key not in own or key not in stored:
            row = stored.get(key) or own[key]
            differences.append(
                f"{place}: only in {'the table' if key in stored else 'the own calculation'}, value {row['value']}"
            )
            continue
        differences += [
            f"{place}: {column} is {stored[key][column]}, own calculation {value}"
            for column, value in own[key].items()
            if stored[key][column] != value
        ]
    what = f"{name}: rows equal to a second calculation in plain Python ({len(empty):,} more rows for empty groups)"
    return compared(what, len(own), differences)


def _recalculate(scenario: Scenario, vintage: int, month: str) -> Part:
    """Run tools/recalculate.py on the raw file and compare its eight measures with the stored ones."""
    what = f"measures of {vintage} in {month} equal to tools/recalculate.py"
    out = scenario.home / f"recalculated-{vintage}.json"
    file = scenario.data.folder / f"sample_perf_{vintage}.txt"
    command = [sys.executable, str(REPOSITORY / "tools" / "recalculate.py"), "--perf", str(file)]
    command += ["--vintage", str(vintage), "--month", month, "--out", str(out)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode:
        return failed(what, done.stderr.strip())
    measures = json.loads(out.read_text(encoding="utf-8"))["measures"]
    month_key = date(int(month[:4]), int(month[4:]), 1)
    stored = {
        row["measure"]: row
        for row in scenario.table("second", "gold.agg_delinquency_month")
        if row["vintage"] == vintage and row["month_key"] == month_key
    }
    differences = []
    for name in sorted(measures.keys() | stored.keys()):
        if name not in measures or name not in stored:
            differences.append(f"{name}: only in {'the raw file' if name in measures else 'the table'}")
            continue
        differences += [
            f"{name}: {column} is {stored[name][column]}, expected {measures[name][column]}"
            for column in _COMPARED
            if not is_same(measures[name][column], stored[name][column])
        ]
    return compared(what, len(measures), differences)
