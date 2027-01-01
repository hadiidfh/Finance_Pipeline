"""The verification tool must never report PASS for something that it did not compare."""

import pytest

from crp.common.errors import UsageError
from crp.verify import check_tests, suites
from crp.verify.area import CommandResult
from crp.verify.outcome import MAX_DIFFERENCES, CheckResult, Part, Status, compared, expect, not_built
from crp.verify.scenario import Scenario

PASSED = Part(Status.PASS, "fine")


def test_a_comparison_without_items_is_a_failure():
    assert compared("rows", 0).status is Status.FAIL
    assert compared("rows", 3) == Part(Status.PASS, "rows: 3 of 3")


@pytest.mark.parametrize(
    ("parts", "status"),
    [
        ([PASSED], Status.PASS),
        ([PASSED, not_built("tags", ["build-silver"])], Status.NOT_BUILT),
        ([not_built("tags", ["build-silver"]), expect("equal", False, "1 and 2")], Status.FAIL),
        ([], Status.FAIL),
    ],
)
def test_the_worst_part_decides_the_status(parts, status):
    assert CheckResult(3, "BALANCE", parts).status is status


def test_differences_are_limited_and_masked():
    part = compared("rows", 50, ["loan F07Q19900001 is wrong", *(f"line {number}" for number in range(20))])
    text = "\n".join(CheckResult(2, "PLANTED ERRORS", [part]).lines())
    assert "F07Q1" not in text
    assert text.count("- line") == MAX_DIFFERENCES - 1
    assert "and 11 more" in text


def test_a_check_that_crashes_has_failed_and_keeps_its_earlier_parts():
    def check():
        yield PASSED
        raise ValueError("cannot read F07Q19900001")

    result = suites._evaluate(3, "BALANCE", check)
    assert result.status is Status.FAIL
    assert result.parts[0] is PASSED
    assert result.parts[1].differences == ("ValueError: cannot read <loan id>",)


def test_a_failed_test_is_reported_with_its_name(tmp_path, monkeypatch):
    (tmp_path / "test_rules.py").write_text("def test_of_a_rule():\n    int('x')\n", encoding="utf-8")
    monkeypatch.setattr(check_tests, "REPOSITORY", tmp_path)
    part = check_tests.run_pytest(tmp_path)
    assert part.status is Status.FAIL
    assert [text.split(" - ")[0] for text in part.differences] == ["FAILED test_rules.py::test_of_a_rule"]


@pytest.mark.parametrize(("suite", "env"), [("fast", "prod"), ("full", "prod"), ("real", "dev"), ("real", "ci")])
def test_made_up_data_never_reaches_prod_and_the_real_suite_only_reads_prod(suite, env):
    with pytest.raises(UsageError):
        suites.run_suite(suite, env)


def test_an_area_without_the_test_prefix_is_refused(tmp_path):
    scenario = Scenario("dev", "files", tmp_path)
    with pytest.raises(UsageError, match="do not allow"):
        scenario._area("main", CRP_AREA="main")


def test_a_part_of_the_scenario_that_did_not_run_gives_its_reason(tmp_path):
    scenario = Scenario("dev", "files", tmp_path, problems={"first": "the first run ended with exit code 1"})
    with pytest.raises(Exception, match="exit code 1"):
        scenario.table("first", "ops.run_log")


def test_the_reason_of_a_command_comes_from_its_log_line():
    lines = 'WARN from Java\n{"event": "command_failed", "error": "bad file"}\nlast line'
    assert CommandResult("run", 3, lines, 1.0).error == "bad file"
    assert CommandResult("run", 1, "Traceback\nKeyError", 1.0).error == "KeyError"
