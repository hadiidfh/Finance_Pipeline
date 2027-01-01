"""The comparisons of checks 2, 3, 4, 6 and 9 find each kind of mistake in small tables."""

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from crp.verify.area import CommandResult
from crp.verify.check_balance import compare_bronze, compare_loss_with_gold, compare_loss_with_source, compare_places
from crp.verify.check_privacy import find_leaks
from crp.verify.check_repeat import compare_content
from crp.verify.check_rows import compare_rows, compare_severity, rejected
from crp.verify.check_trace import trace
from crp.verify.made_up_data import MadeUpData
from crp.verify.outcome import Status
from crp.verify.scenario import Rejection
from crp.verify.totals import compare_totals

FILE = "sample_perf_2007.txt"
EXPECTED = {
    "files": {FILE: {"kind": "performance", "vintage": 2007, "lines": 3}},
    "rows": [
        {"source_file": FILE, "line_no": 2, "case": "jump", "error_tags": ["STATUS_JUMP"], "quarantine": []},
        {"source_file": FILE, "line_no": 3, "case": "date", "error_tags": [], "quarantine": [{"rule_id": "Q-01"}]},
    ],
}


def _silver(line_no, *tags, severity="NONE"):
    return {"source_file": FILE, "line_no": line_no, "error_tags": list(tags), "max_severity": severity}


def _quarantined(line_no, rule="Q-01"):
    return {"source_file": FILE, "line_no": line_no, "rule_id": rule}


GOOD_ROWS = [_silver(1), _silver(2, "STATUS_JUMP", severity="WARN")]


def test_rows_with_the_expected_tags_pass():
    assert compare_rows(EXPECTED, GOOD_ROWS, [_quarantined(3)]).status is Status.PASS


@pytest.mark.parametrize(
    ("rows", "quarantine", "found"),
    [
        ([_silver(1)], [_quarantined(3)], ":2 (jump)"),
        ([_silver(1, "RATE_INVALID"), GOOD_ROWS[1]], [_quarantined(3)], ":1 (clean row)"),
        ([_silver(1) | {"error_tags": None}, GOOD_ROWS[1]], [_quarantined(3)], "found Silver [null]"),
        (GOOD_ROWS, [], "found nowhere"),
        (GOOD_ROWS, [_quarantined(3, "Q-02")], "found quarantine Q-02"),
        ([*GOOD_ROWS, _silver(3)], [_quarantined(3)], "Silver [] and quarantine"),
        ([*GOOD_ROWS, _silver(9)], [_quarantined(3)], ":9: this line is not in the source file"),
    ],
)
def test_every_wrong_row_is_named_with_its_place(rows, quarantine, found):
    part = compare_rows(EXPECTED, rows, quarantine)
    assert part.status is Status.FAIL
    assert len(part.differences) == 1
    assert found in part.differences[0]


def test_the_severity_is_that_of_the_worst_tag():
    both = _silver(1, "STATUS_JUMP", "RATE_INVALID", severity="ERROR")
    assert compare_severity([*GOOD_ROWS, both]).status is Status.PASS
    assert compare_severity([both | {"max_severity": "WARN"}]).status is Status.FAIL


@pytest.mark.parametrize(
    ("exit_code", "error", "sent", "failures"),
    [
        (3, f"{FILE}, line 5: 35 fields expected", 0, 0),
        (0, f"{FILE}, line 5: 35 fields expected", 0, 1),
        (3, "something is wrong", 0, 1),
        (3, f"{FILE}, line 5: 35 fields expected", 7, 1),
    ],
)
def test_a_rejection_needs_the_exit_code_the_reason_and_no_messages(exit_code, error, sent, failures):
    output = json.dumps({"event": "command_failed", "error": error})
    rejection = Rejection("bad file", FILE, 5, "35 fields", CommandResult("run", exit_code, output, 1.0), 10, 10 + sent)
    assert sum(part.status is Status.FAIL for part in rejected(rejection)) == failures


@pytest.fixture
def data(tmp_path):
    lines = ["|".join(["x"] * 8 + ["03", *["x"] * 12, loss, *["x"] * 13]) for loss in ("-100.00", "", "-5.50")]
    (tmp_path / FILE).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8", newline="\n")
    (tmp_path / "expected.json").write_text(json.dumps(EXPECTED), encoding="utf-8")
    return MadeUpData(tmp_path)


@pytest.fixture
def bronze(data):
    lines = enumerate(data.lines(FILE), start=1)
    return [{"source_file": FILE, "line_no": number, "raw_line": line} for number, line in lines]


def test_bronze_holds_every_line_once_and_unchanged(data, bronze):
    assert compare_bronze(data, bronze).status is Status.PASS
    lost, twice = bronze[1:], [*bronze, bronze[0]]
    changed = [bronze[0] | {"raw_line": "x"}, *bronze[1:]]
    added = [*bronze, bronze[0] | {"line_no": 4}]
    for wrong in (lost, twice, changed, added):
        assert len(compare_bronze(data, wrong).differences) == 1


def test_a_bronze_row_goes_to_silver_or_to_quarantine(bronze):
    quarantine = [_quarantined(3), _quarantined(3, "Q-02")]  # two rules, one record
    assert compare_places(bronze, GOOD_ROWS, quarantine).status is Status.PASS
    assert ":3: 0 places" in compare_places(bronze, GOOD_ROWS, []).differences[0]
    assert ":2: 2 places" in compare_places(bronze, GOOD_ROWS, [*quarantine, _quarantined(2)]).differences[0]


def test_a_missing_cent_of_the_losses_is_found():
    silver = [{"vintage": 2007, "exit_code": "03", "actual_loss": Decimal("-100.00")}]
    assert compare_loss_with_gold(silver, silver).status is Status.PASS
    wrong = [silver[0] | {"actual_loss": Decimal("-99.99")}]
    assert compare_loss_with_gold(silver, wrong).differences == (
        "vintage 2007, exit code 03: -100.00 and -99.99 dollars",
    )


def test_the_content_is_compared_without_run_and_load_time():
    def rows(run, *values):
        now = datetime.now(UTC)
        return [{"id": number, "value": value, "run_id": run, "loaded_at": now} for number, value in enumerate(values)]

    before = rows("a", 1, 2, 2)
    assert compare_content("t", before, list(reversed(rows("b", 1, 2, 2)))).status is Status.PASS
    assert compare_content("t", before, [*rows("b", 1, 2, 2), rows("b", 1)[0]]).status is Status.FAIL
    changed = compare_content("t", before, rows("b", 1, 2, 3))
    assert "Columns that differ: value" in changed.differences[0]


def test_the_time_of_the_saved_bls_response_is_content():
    early, late = ({"value": 1, "retrieved_at": datetime(2026, 1, day, tzinfo=UTC)} for day in (1, 2))
    assert compare_content("t", [early], [late]).status is Status.FAIL


def test_the_trace_needs_file_checksum_and_loading_run():
    run_input = [{"run_id": "r2", "source_file": FILE, "checksum": "c", "loaded_by_run_id": "r1"}]
    manifest = [{"run_id": "r1", "source_file": FILE, "checksum": "c", "status": "sent"}]
    assert trace("r2", run_input, manifest, {FILE: "c"}).status is Status.PASS
    assert "does not name" in trace("r3", run_input, manifest, {FILE: "c"}).differences[0]
    assert "another checksum" in trace("r2", run_input, manifest, {FILE: "d"}).differences[0]
    assert "no messages" in trace("r2", run_input, [], {FILE: "c"}).differences[0]


def test_leaks_are_named_by_place_and_kind_and_never_quoted():
    texts = {"ops.run_log": ["fine", "key 12345abc"], "output": ["F07Q59900001", "|".join("abcdefghijkl")]}
    part = find_leaks("texts", texts, ["12345abc", ""])
    assert part.differences == (
        "ops.run_log, line 2: a key",
        "output, line 1: a loan ID",
        "output, line 2: a part of a source line",
    )


def test_control_totals_are_compared_without_showing_a_number():
    counted = {2007: {"performance": {"lines": 3, "loans_by_exit_code": {"01": 2, "02": 0}, "rate_unreadable": 9}}}
    stored = {2007: {"performance": {"lines": 3, "loans_by_exit_code": {"01": 2}}}}
    assert compare_totals(counted, stored).status is Status.PASS
    stored[2007]["performance"]["loans_by_exit_code"]["01"] = 7
    assert compare_totals(counted, stored).differences == ("2007 performance loans_by_exit_code 01: no match",)
    assert compare_totals(counted, {}).status is Status.FAIL


def test_the_loss_of_a_quarantined_row_counts_too(data, bronze):
    performance = [
        {"vintage": 2007, "exit_code": "03", "actual_loss": Decimal("-100.00")},
        {"vintage": 2007, "exit_code": "03", "actual_loss": None},
    ]
    quarantine = [bronze[2] | {"vintage": 2007, "record_key": "k", "rule_id": rule} for rule in ("Q-01", "Q-02")]
    assert compare_loss_with_source(data, performance, quarantine).status is Status.PASS
    assert compare_loss_with_source(data, performance, []).status is Status.FAIL
