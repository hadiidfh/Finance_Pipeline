"""Compare the stored tables with tools/control_totals.py, number by number (checks 3 and 10)."""

from collections.abc import Iterator
from pathlib import Path

from crp.common.settings import Settings
from crp.verify.made_up_data import load_tool
from crp.verify.outcome import Part, compared

Totals = dict[int, dict[str, dict[str, object]]]

# What the pipeline does not store as a number: the layout is checked before loading, a value that cannot be read is in
# quarantine, and VantageScore is left out of Silver (T-14).
_NOT_STORED = {
    "lines_by_field_count",
    "lines_missing_loan_id",
    "lines_invalid_report_month",
    "actual_loss_unreadable",
    "rate_unreadable",
    "vantage_score_9999",
    "vantage_score_empty",
    "vantage_score_other",
}


def control_totals_of(folder: Path, settings: Settings) -> Totals:
    """Count the loan files of a folder."""
    names = settings.source_files
    return {
        vintage: count_files(
            folder / names.origination.format(vintage=vintage), folder / names.performance.format(vintage=vintage)
        )
        for vintage in settings.vintages
    }


def count_files(origination: Path, performance: Path) -> dict[str, dict[str, object]]:
    tool = load_tool("control_totals")
    with origination.open("rb") as orig_lines, performance.open("rb") as perf_lines:
        return {
            "origination": tool.count_origination(orig_lines),
            "performance": tool.count_performance(perf_lines),
        }


def compare_totals(counted: Totals, stored: Totals) -> Part:
    """Return the comparison without any number, because on real data a total can come from fewer than 10 loans."""
    found = list(pairs(counted, stored))
    differences = [f"{name}: no match" for name, left, right in found if left != right]
    return compared("control totals equal to the stored tables", len(found), differences)


def pairs(counted: Totals, stored: Totals) -> Iterator[tuple[str, object, object]]:
    """Give the name, the counted and the stored value of every number."""
    for vintage, sections in counted.items():
        for section, numbers in sections.items():
            found = stored.get(vintage, {}).get(section, {})
            for name in sorted((numbers.keys() | found.keys()) - _NOT_STORED):
                left, right = numbers.get(name), found.get(name)
                if isinstance(left, dict) and isinstance(right, dict):
                    for key in sorted(left.keys() | right.keys()):
                        # A code without any loan is absent on one side and 0 on the other.
                        yield f"{vintage} {section} {name} {key}", left.get(key, 0), right.get(key, 0)
                else:
                    yield f"{vintage} {section} {name}", left, right
