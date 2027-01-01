"""Tests for tools/control_totals.py. All lines and loan IDs are made up."""

import importlib.util
import json
import random
import zipfile
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "control_totals.py"
spec = importlib.util.spec_from_file_location("control_totals", TOOL)
control_totals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(control_totals)

A, B, C = "F07Q19900001", "F07Q19900002", "F07Q19900003"


def orig(loan_id, **values):
    row = dict.fromkeys(control_totals.ORIG_COLUMNS, "")
    row.update(loan_id=loan_id, fico="700", dti="35", orig_rate="6.125", harp_indicator="N")
    row.update(vantage_score="9999")
    row.update(values)
    return "|".join(row.values())


def perf(loan_id, month, status="00", **values):
    row = dict.fromkeys(control_totals.PERF_COLUMNS, "")
    row.update(loan_id=loan_id, report_month=month, status_code=status)
    row.update(current_upb="100000.00", current_rate="6.125", eltv="80")
    row.update(values)
    return "|".join(row.values())


@pytest.fixture
def run(tmp_path):
    """Run the tool like a user does and return the JSON of the section."""

    def _run(section, lines):
        source, out = tmp_path / "source.txt", tmp_path / "totals.json"
        source.write_text("".join(line + "\n" for line in lines), encoding="ascii", newline="")
        option = "--orig" if section == "origination" else "--perf"
        assert control_totals.main([option, str(source), "--out", str(out)]) == 0
        return json.loads(out.read_text(encoding="utf-8"))[section]

    return _run


def test_origination_counts(run):
    totals = run(
        "origination",
        [
            orig(A, fico="9999", dti="999", harp_indicator="Y", postal_code="000"),
            orig(B, dti="999", units="99", channel="9", orig_rate="0", vantage_score="720"),
            orig(C, ltv="999", orig_rate="12", vantage_score=""),
            orig(C, orig_rate="12.001"),
        ],
    )
    assert (totals["lines"], totals["distinct_loans"]) == (4, 3)
    assert {name: n for name, n in totals["placeholders"].items() if n} == {
        "fico": 1,
        "dti": 2,
        "ltv": 1,
        "units": 1,
        "channel": 1,
        "postal_code": 1,
    }
    assert (totals["dti_999_harp_y"], totals["dti_999_not_harp_y"]) == (1, 1)
    assert totals["rate_invalid"] == 2
    assert totals["vantage_score_9999"] == 2
    assert (totals["vantage_score_empty"], totals["vantage_score_other"]) == (1, 1)


def test_wrong_field_count_is_counted_and_not_used(run):
    totals = run("performance", [perf(A, "200701"), perf(B, "200701") + "|", "text", ""])
    assert totals["lines"] == 4
    assert totals["lines_by_field_count"] == {"35": 1, "36": 1, "1": 2}
    assert totals["distinct_loans"] == 1


def test_status_steps_jumps_and_gaps(run):
    totals = run(
        "performance",
        [
            perf(A, "200711", "00"),
            perf(A, "200712", "01"),  # step over one month, up by 1
            perf(A, "200801", "03"),  # step over the new year, up by 2: jump
            perf(A, "200802", "00"),  # step, down
            perf(A, "200804", "05"),  # missing month: a gap, not a step
            perf(A, "200805", "RA"),  # not two digits: no step
            perf(A, "200806", "09"),  # no step
            perf(B, "200807", "XX"),
            perf(C, "200808", "04"),  # other loan: no step, no gap
        ],
    )
    assert totals["status_steps_compared"] == 3
    assert totals["status_jump"] == 1
    assert totals["month_gap"] == 1
    assert (totals["status_ra_rows"], totals["status_xx_rows"]) == (1, 1)
    assert (totals["first_report_month"], totals["last_report_month"]) == ("200711", "200808")


def test_losses_are_exact_and_empty_is_not_zero(run):
    totals = run(
        "performance",
        [
            perf(A, "200901", exit_code="03", actual_loss="0.10"),
            perf(B, "200901", exit_code="03", actual_loss="0.20"),
            perf(C, "200901", exit_code="09", actual_loss="-3000.00"),
            perf("F07Q19900004", "200901", exit_code="02", actual_loss=""),
            perf("F07Q19900005", "200901", exit_code="15", actual_loss="0.00"),
            perf("F07Q19900006", "200901"),
        ],
    )
    assert totals["actual_loss_rows"] == 4
    assert totals["actual_loss_by_exit_code"] == {"03": "0.30", "09": "-3000.00", "15": "0.00"}
    assert totals["loans_by_exit_code"] == {"02": 1, "03": 2, "09": 1, "15": 1, "none": 1}


def test_row_counts_at_the_boundaries(run):
    totals = run(
        "performance",
        [
            perf(A, "200901", current_upb="0.00"),
            perf(A, "200902", current_upb="0.00", exit_code="01"),
            perf(B, "200901", current_upb="", current_rate="0"),
            perf(B, "200902", current_upb="0.01", current_rate="12.000"),
            perf(B, "200903", current_rate="12.001", assistance_plan="F", eltv="999"),
            perf(B, "200904", current_rate="", assistance_plan="R"),
            perf(B, "200905", current_rate="abc", actual_loss="abc"),
        ],
    )
    assert totals["upb_zero_active"] == 1
    assert (totals["rate_invalid"], totals["rate_unreadable"]) == (2, 1)
    assert (totals["actual_loss_rows"], totals["actual_loss_unreadable"]) == (1, 1)
    assert (totals["plan_f_rows"], totals["eltv_999"]) == (1, 1)


def test_loans_meeting_brl_01(run):
    totals = run(
        "performance",
        [
            perf(A, "200901", "03"),
            perf(A, "200902", "04"),
            perf(B, "200901", "02"),
            perf(C, "200901", "00", exit_code="03"),
            perf("F07Q19900004", "200901", "RA"),
            perf("F07Q19900005", "200901", "00", exit_code="15"),
        ],
    )
    assert totals["loans_meeting_brl_01"] == 2


def test_duplicate_months_do_not_depend_on_the_row_order(run):
    lines = [
        perf(A, "200901", "00"),
        perf(A, "200901", "00"),  # same status: one record
        perf(A, "200902", "00"),
        perf(B, "200901", "00"),
        perf(B, "200902", "01"),  # two answers for one month: status not compared
        perf(B, "200902", "05"),
        perf(B, "200903", "02"),
    ]
    totals = run("performance", lines)
    assert totals["duplicate_loan_month_rows"] == 2
    assert totals["status_steps_compared"] == 1
    assert (totals["status_jump"], totals["month_gap"]) == (0, 0)
    assert run("performance", lines[::-1]) == totals


def test_rows_without_a_usable_key(run):
    totals = run("performance", [perf("", "200901", "03"), perf(A, "200913"), perf(A, "200901")])
    assert totals["lines_missing_loan_id"] == 1
    assert totals["lines_invalid_report_month"] == 1
    assert totals["distinct_loans"] == 1
    assert totals["loans_meeting_brl_01"] == 0


def test_shuffled_file_gives_the_same_totals(run, monkeypatch):
    # Small blocks, so that the test also covers loans in different memory blocks.
    monkeypatch.setattr(control_totals, "LOANS_PER_BLOCK", 7)
    rng = random.Random(2007)
    lines, steps, jumps, gaps = [], 0, 0, 0
    for number in range(50):
        previous = None
        for month in range(40):
            if rng.random() < 0.05:
                previous = None if previous is None else "gap"
                continue
            status = rng.choice([0, 0, 1, 2, 3])
            if previous == "gap":
                gaps += 1
            elif previous is not None:
                steps += 1
                jumps += status > previous + 1
            previous = status
            year_month = f"{2007 + month // 12}{month % 12 + 1:02d}"
            lines.append(perf(f"F07Q1{9900000 + number}", year_month, f"{status:02d}"))

    ordered = run("performance", lines)
    assert (ordered["status_steps_compared"], ordered["status_jump"]) == (steps, jumps)
    assert ordered["month_gap"] == gaps
    assert min(steps, jumps, gaps) > 0
    rng.shuffle(lines)
    assert run("performance", lines) == ordered


def test_nested_zip_gives_the_same_bytes_as_the_plain_file(tmp_path):
    plain = tmp_path / "perf.txt"
    plain.write_text(perf(A, "200701") + "\r\n" + perf(A, "200702", "02"), newline="")
    inner, outer = tmp_path / "inner.zip", tmp_path / "outer.zip"
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(plain, "perf.txt")
    with zipfile.ZipFile(outer, "w") as archive:
        archive.write(inner, "inner.zip")

    outputs = []
    for source in (plain, f"{inner}!perf.txt", f"{outer}!inner.zip!perf.txt"):
        out = tmp_path / "out.json"
        assert control_totals.main(["--perf", str(source), "--out", str(out)]) == 0
        outputs.append(out.read_bytes())
    assert outputs[0] == outputs[1] == outputs[2]
    assert json.loads(outputs[0])["performance"]["status_jump"] == 1


def test_pilot_check_fails_on_other_data_and_shows_no_numbers(tmp_path, capsys):
    orig_file, perf_file = tmp_path / "orig.txt", tmp_path / "perf.txt"
    orig_file.write_text(orig(A) + "\n")
    perf_file.write_text(perf(A, "200701") + "\n")
    arguments = ["--orig", str(orig_file), "--perf", str(perf_file), "--check", "pilot-2007Q1"]
    assert control_totals.main(arguments) == 1
    printed = capsys.readouterr().out.splitlines()
    assert len(printed) == 10
    assert all(line.endswith(": no match") for line in printed)


def test_pilot_check_passes_on_the_known_answers(capsys):
    origination = {"lines": 302_331, "distinct_loans": 302_331}
    performance = {
        "lines": 19_455_523,
        "actual_loss_rows": 24_436,
        "status_steps_compared": 19_033_453,
        "status_jump": 7_049,
        "month_gap": 199,
        "upb_zero_active": 3,
        "rate_invalid": 29,
        "plan_f_rows": 26_301,
        "loans_meeting_brl_01": 47_461,
    }
    totals = {"origination": origination, "performance": performance}
    assert control_totals.run_checks("pilot-2007Q1", totals)
    assert "no match" not in capsys.readouterr().out


def test_missing_file_gives_a_clear_message(tmp_path, capsys):
    assert control_totals.main(["--perf", str(tmp_path / "missing.txt")]) == 2
    assert "Cannot read the performance file" in capsys.readouterr().err
