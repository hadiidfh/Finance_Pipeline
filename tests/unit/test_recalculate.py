"""Tests for tools/recalculate.py. All lines and loan IDs are made up."""

import datetime
import importlib.util
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "recalculate.py"
spec = importlib.util.spec_from_file_location("recalculate", TOOL)
recalculate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recalculate)


def perf(number, status="00", upb="100000.00", exit_code="", month="201206"):
    fields = [""] * recalculate.PERF_FIELD_COUNT
    fields[recalculate.LOAN_ID] = f"F07Q1{9900000 + number}"
    fields[recalculate.REPORT_MONTH] = month
    fields[recalculate.CURRENT_UPB] = upb
    fields[recalculate.STATUS_CODE] = status
    fields[recalculate.EXIT_CODE] = exit_code
    return "|".join(fields)


def brl_14_lines():
    """200 active loans: 4 XX, 1 RA, 14 at 30+ (5 of them at 90+), 181 current."""
    statuses = ["XX"] * 4 + ["RA"] + ["01"] * 6 + ["02"] * 3 + ["03"] * 4 + ["12"] + ["00"] * 181
    return [perf(number, status) for number, status in enumerate(statuses)]


@pytest.fixture
def run(tmp_path):
    def _run(lines, *options):
        source = tmp_path / "perf.txt"
        source.write_text("".join(line + "\n" for line in lines), encoding="ascii", newline="")
        arguments = ["--perf", str(source), "--vintage", "2007", "--month", "201206", *options]
        return recalculate.main(arguments)

    return _run


@pytest.fixture
def measures(run, tmp_path):
    def _measures(lines):
        out = tmp_path / "result.json"
        assert run(lines, "--out", str(out)) == 0
        return json.loads(out.read_text(encoding="utf-8"))["measures"]

    return _measures


def test_brl_14_example(measures):
    result = measures(brl_14_lines())
    assert result["rate_30_plus_loans"] == {
        "measure_type": "rate",
        "numerator": "14.00",
        "denominator": "195.00",
        "loans_behind": 195,
        "value": "0.071795",
    }
    assert result["rate_90_plus_loans"]["value"] == "0.025641"
    assert result["active_loans"]["value"] == "200.000000"
    assert result["loans_xx"]["numerator"] == "4.00"
    assert result["loans_ra"]["numerator"] == "1.00"


def test_only_active_rows_of_the_month_count(measures):
    result = measures(
        [
            perf(1, "00", "100.10"),
            perf(2, "01", "200.20"),
            perf(3, "03", "300.30"),
            perf(4, "XX", "400.40"),
            perf(5, "03", "999.00", exit_code="09"),
            perf(1, "03", "999.00", month="201205"),
            perf(1, "03", "999.00", month="201207"),
        ]
    )
    assert result["active_loans"]["numerator"] == "4.00"
    assert result["active_balance"]["numerator"] == "1001.00"
    assert result["active_balance"]["loans_behind"] == 4
    assert result["rate_30_plus_balance"]["numerator"] == "500.50"
    assert result["rate_30_plus_balance"]["denominator"] == "600.60"
    assert result["rate_30_plus_balance"]["value"] == "0.833333"
    assert result["rate_90_plus_balance"]["value"] == "0.500000"
    assert result["rate_90_plus_balance"]["loans_behind"] == 3


def test_rates_are_null_without_a_denominator(measures):
    result = measures([perf(1, "XX"), perf(2, "RA")])
    assert result["rate_30_plus_loans"]["denominator"] == "0.00"
    assert result["rate_30_plus_loans"]["value"] is None
    assert result["rate_90_plus_balance"]["value"] is None


def test_value_is_rounded_half_up(measures):
    # 1 / 128 = 0.0078125, exactly half way. Rounding to even would give 0.007812.
    result = measures([perf(0, "01")] + [perf(number) for number in range(1, 128)])
    assert result["rate_30_plus_loans"]["value"] == "0.007813"


@pytest.mark.parametrize(
    ("extra_line", "message"),
    [
        (perf(1), "1 rows of month 201206 repeat a loan"),
        (perf(2) + "|", "1 lines do not have 35 fields"),
        (perf(2, upb="abc"), "1 rows of month 201206 have an unreadable balance"),
    ],
)
def test_stops_with_a_count_when_the_comparison_is_not_fair(run, capsys, extra_line, message):
    assert run([perf(1), extra_line]) == 2
    printed = capsys.readouterr()
    assert message in printed.err
    assert "F07Q1" not in printed.err + printed.out


def test_stops_when_the_month_is_not_in_the_file(run, capsys):
    assert run([perf(1, month="201205")]) == 2
    assert "no rows for month 201206" in capsys.readouterr().err


def write_export(folder, change=None):
    """Write the BRL-14 month as the pipeline exports it, with other months beside it."""
    pa = pytest.importorskip("pyarrow")
    parquet = pytest.importorskip("pyarrow.parquet")
    numbers = [
        ("active_loans", "count", "200", "1", 200, "200"),
        ("active_balance", "total", "20000000", "1", 200, "20000000"),
        ("loans_xx", "count", "4", "1", 4, "4"),
        ("loans_ra", "count", "1", "1", 1, "1"),
        ("rate_30_plus_loans", "rate", "14", "195", 195, "0.071795"),
        ("rate_90_plus_loans", "rate", "5", "195", 195, "0.025641"),
        ("rate_30_plus_balance", "rate", "1400000", "19500000", 195, "0.071795"),
        ("rate_90_plus_balance", "rate", "500000", "19500000", 195, "0.025641"),
    ]
    rows = [
        {
            "vintage": vintage,
            "month_key": month,
            "measure": name,
            "measure_type": kind,
            "numerator": Decimal(numerator),
            "denominator": Decimal(denominator),
            "loans_behind": loans,
            "value": Decimal(value),
            "low_observations": False,
        }
        for vintage, month in (
            (2007, datetime.date(2012, 6, 1)),
            (2007, datetime.date(2012, 7, 1)),
            (2015, datetime.date(2012, 6, 1)),
        )
        for name, kind, numerator, denominator, loans, value in numbers
    ]
    if change:
        change(rows)
    schema = pa.schema(
        [
            ("vintage", pa.int32()),
            ("month_key", pa.date32()),
            ("measure", pa.string()),
            ("measure_type", pa.string()),
            ("numerator", pa.decimal128(18, 2)),
            ("denominator", pa.decimal128(18, 2)),
            ("loans_behind", pa.int32()),
            ("value", pa.decimal128(18, 6)),
            ("low_observations", pa.bool_()),
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    parquet.write_table(table, folder / "agg_delinquency_month.parquet")


def test_export_matches(run, tmp_path, capsys):
    write_export(tmp_path)
    assert run(brl_14_lines(), "--export", str(tmp_path)) == 0
    printed = capsys.readouterr().out.splitlines()
    assert len(printed) == 8
    assert all(line.endswith(": match") for line in printed)


def test_export_with_one_small_difference(run, tmp_path, capsys):
    def change(rows):
        rows[4]["value"] = Decimal("0.071794")

    write_export(tmp_path, change)
    assert run(brl_14_lines(), "--export", str(tmp_path)) == 1
    printed = capsys.readouterr().out.splitlines()
    assert [line for line in printed if "no match" in line] == ["rate_30_plus_loans: no match"]


@pytest.mark.parametrize(
    "change",
    [lambda rows: rows.pop(0), lambda rows: rows.append(dict(rows[0]))],
    ids=["missing measure", "measure twice"],
)
def test_export_needs_each_measure_exactly_once(run, tmp_path, capsys, change):
    write_export(tmp_path, change)
    assert run(brl_14_lines(), "--export", str(tmp_path)) == 1
    assert "active_loans: no match" in capsys.readouterr().out


def test_missing_export_gives_a_clear_message(run, tmp_path, capsys):
    pytest.importorskip("pyarrow")
    assert run(brl_14_lines(), "--export", str(tmp_path)) == 2
    assert "Cannot read the export" in capsys.readouterr().err


def test_calculation_runs_without_installed_packages(tmp_path):
    source = tmp_path / "perf.txt"
    source.write_text(perf(1) + "\n")
    # -I and -S switch off every installed package, so pyarrow cannot be found.
    command = [sys.executable, "-I", "-S", str(TOOL), "--perf", str(source)]
    command += ["--vintage", "2007", "--month", "201206"]
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    assert json.loads(done.stdout)["measures"]["active_loans"]["numerator"] == "1.00"
