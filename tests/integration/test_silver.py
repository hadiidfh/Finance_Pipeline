"""Silver after a complete run: every line has the tags, the place and the values that were planned for it."""

from collections import defaultdict
from typing import Any

import pytest

from crp.checks.records import DQ_RESULT
from crp.common.context import Context
from crp.silver.build_silver import LOAN_TABLES
from crp.silver.quarantine import QUARANTINE
from stored import wrong_examples

Line = tuple[str, int]


def lines_in_silver(ctx: Context) -> dict[Line, list[str]]:
    """Return the tags of every line that is in Silver."""
    found = {}
    for table in LOAN_TABLES.values():
        for row in ctx.tables.read(table).select("source_file", "line_no", "error_tags").collect():
            found[row["source_file"], row["line_no"]] = row["error_tags"]
    return found


def lines_in_quarantine(ctx: Context) -> dict[Line, list[str]]:
    """Return the rules that sent a line to the quarantine."""
    found = defaultdict(list)
    for row in ctx.tables.read(QUARANTINE).collect():
        found[row["source_file"], row["line_no"]].append(row["rule_id"])
    return {line: sorted(rules) for line, rules in found.items()}


@pytest.mark.tc(19)
def test_every_planted_error_is_found_and_nothing_else(built: Context, expected: dict[str, Any]) -> None:
    planned = {(row["source_file"], row["line_no"]): row for row in expected["rows"]}
    quarantined = {
        line: sorted(reason["rule_id"] for reason in row["quarantine"])
        for line, row in planned.items()
        if row["quarantine"]
    }
    assert lines_in_quarantine(built) == quarantined
    silver = lines_in_silver(built)
    lines = {(name, number) for name, file in expected["files"].items() for number in range(1, file["lines"] + 1)}
    assert silver.keys() == lines - quarantined.keys()
    wrong = {
        line: tags for line, tags in silver.items() if tags != (planned[line]["error_tags"] if line in planned else [])
    }
    assert wrong == {}


@pytest.mark.tc(13)
@pytest.mark.tc(41)
def test_the_values_of_the_examples(built: Context, expected: dict[str, Any]) -> None:
    examples = [example for example in expected["examples"] if example["table"].startswith("silver.")]
    assert len(examples) == 31
    assert wrong_examples(built, examples) == []


def test_every_reason_says_which_rule_and_which_fields(built: Context) -> None:
    rows = built.tables.read(QUARANTINE).collect()
    assert {row["rule_id"] for row in rows} == {"BUS-02", "SCH-02", "SCH-03", "SCH-04"}
    assert all(row["reason"].partition(":")[0].isupper() and row["raw_line"] for row in rows)


def test_the_number_of_every_tag_is_stored(built: Context, expected: dict[str, Any]) -> None:
    """The counts in ops.dq_result equal the planted cases, also where a tag was not used at all."""
    planned: dict[tuple[str, int], int] = defaultdict(int)
    for row in expected["rows"]:
        for tag in row["error_tags"] or []:  # a quarantined row has no tags
            planned[tag, expected["files"][row["source_file"]]["vintage"]] += 1
    for tag, vintages in expected["ops_counts"].items():
        planned.update({(tag, int(vintage)): number for vintage, number in vintages.items() if number})
    stored: dict[tuple[str, int], int] = defaultdict(int)
    # check-gold looks at all vintages in every run, so its counts of the last run are enough.
    for row in (
        built.tables.read(DQ_RESULT).where("kind = 'tag' AND (layer = 'silver' OR run_id = 'built-1')").collect()
    ):
        stored[row["name"], row["vintage"]] += row["failed"]
    assert {key: number for key, number in stored.items() if number} == planned
    assert len(stored) > len(planned)
