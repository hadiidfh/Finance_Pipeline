"""The economic data from the saved files to the checked Silver tables. All values are made up."""

import dataclasses
import io
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

import make_fixture
from conftest import MakeContext
from crp.bronze import load_economic
from crp.bronze.load_economic import BLS_TABLE, FRED_TABLE
from crp.checks.check import BLOCK, WARN, Check
from crp.checks.economic import MORTGAGE_TABLE, UNEMPLOYMENT_TABLE, economic_checks
from crp.checks.records import SOURCE_MANIFEST
from crp.common.context import Context
from crp.common.errors import PipelineError
from crp.common.storage import RAW_UNEMPLOYMENT_FOLDER, raw_mortgage_rate_path
from crp.silver.economic_tables import mortgage_rate_week, state_unemployment

FIRST_TIME, SECOND_TIME = "20261230T080000Z", "20261231T080000Z"
TEXAS = "LASST480000000000003"
Series = dict[str, list[dict]]


def save_response(ctx: Context, edit: Callable[[Series], None] | None = None, time: str = FIRST_TIME) -> None:
    """Save the made-up response in two parts. `edit` changes the values of the series first."""
    answer = make_fixture.bls_response(make_fixture.STATE_FIPS)
    values: Series = {entry["seriesID"]: entry["data"] for entry in answer["Results"]["series"]}
    if edit:
        edit(values)
    series = [{"seriesID": name, "data": data} for name, data in values.items()]
    for number, group in enumerate((series[:50], series[50:]), start=1):
        content = json.dumps(answer | {"Results": {"series": group}}).encode()
        path = f"{RAW_UNEMPLOYMENT_FOLDER}/retrieved_at={time}/part-{number}.json"
        ctx.storage.write(path, io.BytesIO(content))


def save_weeks(ctx: Context, lines: list[str]) -> None:
    ctx.storage.write(raw_mortgage_rate_path(ctx.settings), io.BytesIO("".join(f"{line}\n" for line in lines).encode()))


def edit_value(series_id: str, year: int, month: int, value: str | None) -> Callable[[Series], None]:
    def edit(values: Series) -> None:
        for entry in values[series_id]:
            if (entry["year"], entry["period"]) == (str(year), f"M{month:02d}"):
                entry["value"] = value

    return edit


def build(ctx: Context) -> dict[str, Check]:
    """Load Bronze, write both Silver tables as build-silver does, and return the checks by name."""
    load_economic.run(ctx)
    ctx.tables.replace(UNEMPLOYMENT_TABLE, state_unemployment(ctx))
    ctx.tables.replace(MORTGAGE_TABLE, mortgage_rate_week(ctx))
    return {check.name: check for check in economic_checks(ctx)}


def failed(checks: dict[str, Check]) -> set[str]:
    return {name for name, check in checks.items() if not check.passed}


def content(ctx: Context, table: str) -> list[tuple]:
    rows = ctx.tables.read(table).drop("run_id", "loaded_at")
    return sorted(map(tuple, rows.collect()), key=repr)


@pytest.fixture
def weeks() -> list[str]:
    return make_fixture.mortgage_rate_lines()


# --- The whole way with good data ---


@pytest.mark.tc(35)
@pytest.mark.tc(42)
def test_made_up_data_passes_and_october_2025_is_listed(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_weeks(ctx, weeks)
    checks = build(ctx)
    assert failed(checks) == {"dq_unemployment_months"}
    months = checks["dq_unemployment_months"]
    assert (months.severity, months.failed, months.checked) == (WARN, 51, 51 * 234)
    assert "2025-10 (all states)" in months.detail
    assert "retrieved 2026-12-30 08:00:00 UTC" in months.detail
    assert "51 of 51 series" in checks["dq_unemployment_series"].detail
    assert "1017 weeks with a rate from 2007-01-04 to 2026-06-25, 0 of 234" in checks["dq_mortgage_rate_months"].detail
    blocking = {name for name, check in checks.items() if check.severity == BLOCK}
    assert blocking == {
        "dq_unemployment_unique",
        "dq_unemployment_values",
        "dq_unemployment_series",
        "dq_mortgage_rate_unique",
        "dq_mortgage_rate_values",
    }


def test_values_and_types_in_silver(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_weeks(ctx, weeks)
    build(ctx)
    unemployment = ctx.tables.read(UNEMPLOYMENT_TABLE)
    assert dict(unemployment.dtypes) == {
        "state_code": "string",
        "month": "date",
        "unemployment_rate": "decimal(6,3)",
        "missing_reason": "string",
        "series_id": "string",
        "retrieved_at": "timestamp",
        "source_file": "string",
        "run_id": "string",
        "loaded_at": "timestamp",
    }
    texas = {row["month"]: row for row in unemployment.where("state_code = 'TX'").collect()}
    assert texas[date(2021, 3, 1)]["unemployment_rate"] == Decimal("6.900")
    assert texas[date(2021, 3, 1)]["missing_reason"] is None
    assert texas[date(2025, 10, 1)]["unemployment_rate"] is None
    assert texas[date(2025, 10, 1)]["missing_reason"] == "not_published"

    mortgage = ctx.tables.read(MORTGAGE_TABLE)
    assert dict(mortgage.dtypes)["mortgage_rate"] == "decimal(6,3)"
    march = mortgage.where("week_date BETWEEN '2021-03-01' AND '2021-03-31'").orderBy("week_date").collect()
    assert [str(row["mortgage_rate"]) for row in march] == ["3.020", "3.050", "3.090", "3.170"]


def test_bronze_holds_every_text_as_received(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_weeks(ctx, weeks)
    load_economic.run(ctx)
    texas = ctx.tables.read(BLS_TABLE).where(f"series_id = '{TEXAS}'")
    october = texas.where("year = '2025' AND period = 'M10'").first()
    assert october["value"] == "-"
    assert json.loads(october["footnotes"]) == [{"code": "X", "text": "Data not available (made-up note)."}]
    assert october["source_file"] == f"retrieved_at={FIRST_TIME}/part-1.json"
    lines = {row["line_no"]: row["raw_line"] for row in ctx.tables.read(FRED_TABLE).collect()}
    assert lines == dict(enumerate(weeks[1:], start=2))


# --- Loading again, and a newer response ---


@pytest.mark.tc(43)
def test_a_second_load_gives_the_same_tables(make_ctx: MakeContext, weeks: list[str]) -> None:
    first, second = make_ctx(run_id="run-1"), make_ctx(run_id="run-2")
    save_response(first)
    save_weeks(first, weeks)
    tables = (BLS_TABLE, FRED_TABLE, UNEMPLOYMENT_TABLE, MORTGAGE_TABLE)
    build(first)
    before = {table: content(first, table) for table in tables}
    versions = {table: first.tables.version(table) for table in tables}
    build(second)
    assert {table: content(second, table) for table in tables} == before
    assert {table: second.tables.version(table) - versions[table] for table in tables} == dict.fromkeys(tables, 1)


def test_the_newer_response_is_used(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_response(ctx, edit_value(TEXAS, 2021, 3, "7.1"), time=SECOND_TIME)
    save_weeks(ctx, weeks)
    checks = build(ctx)
    assert "dq_unemployment_unique" not in failed(checks)
    row = ctx.tables.read(UNEMPLOYMENT_TABLE).where("state_code = 'TX' AND month = '2021-03-01'").first()
    assert row["unemployment_rate"] == Decimal("7.100")
    assert row["retrieved_at"].astimezone(UTC) == datetime(2026, 12, 31, 8, tzinfo=UTC)
    assert row["source_file"].startswith(f"retrieved_at={SECOND_TIME}/")
    assert ctx.tables.read(BLS_TABLE).select("retrieved_at").distinct().count() == 2


def test_every_loaded_file_is_in_the_manifest(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_response(ctx, time=SECOND_TIME)
    save_weeks(ctx, weeks)
    load_economic.run(ctx)
    manifest = ctx.tables.read(SOURCE_MANIFEST).collect()
    assert len(manifest) == 5
    assert {(row["status"], row["file_type"]) for row in manifest} == {
        ("loaded", "unemployment"),
        ("loaded", "mortgage_rate"),
    }
    assert all(len(row["checksum"]) == 64 for row in manifest)
    assert sum(row["lines"] for row in manifest) == 2 * 51 * 234 + 1017
    assert {row["file_type"]: row["retrieved_at"] is not None for row in manifest} == {
        "unemployment": True,
        "mortgage_rate": False,
    }


def test_missing_files_stop_the_step(ctx: Context, weeks: list[str]) -> None:
    save_weeks(ctx, weeks)
    with pytest.raises(PipelineError, match="fetch-bls"):
        load_economic.run(ctx)


def test_missing_mortgage_file_stops_the_step(ctx: Context) -> None:
    save_response(ctx)
    with pytest.raises(PipelineError, match="add-raw"):
        load_economic.run(ctx)


def test_wrong_mortgage_header_stops_the_step(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_weeks(ctx, ["DATE,RATE", *weeks[1:]])
    with pytest.raises(PipelineError, match="observation_date,MORTGAGE30US"):
        load_economic.run(ctx)
    assert not ctx.tables.exists(BLS_TABLE)


# --- Gaps and errors in the unemployment data ---


def test_gaps_are_listed_and_not_filled(ctx: Context, weeks: list[str]) -> None:
    def edit(values: Series) -> None:
        edit_value(TEXAS, 2012, 3, "")(values)
        edit_value(TEXAS, 2012, 4, None)(values)
        values[TEXAS] = [row for row in values[TEXAS] if (row["year"], row["period"]) != ("2012", "M05")]

    save_response(ctx, edit)
    save_weeks(ctx, weeks)
    checks = build(ctx)
    assert failed(checks) == {"dq_unemployment_months"}
    detail = checks["dq_unemployment_months"].detail
    assert "2012-03 (TX), 2012-04 (TX), 2012-05 (TX), 2025-10 (all states)" in detail
    assert checks["dq_unemployment_months"].failed == 54
    spring = "state_code = 'TX' AND month BETWEEN '2012-03-01' AND '2012-05-01'"
    stored = ctx.tables.read(UNEMPLOYMENT_TABLE).where(spring).select("unemployment_rate", "missing_reason").collect()
    assert [tuple(row) for row in stored] == [(None, "not_published")] * 2


def test_a_series_without_data_blocks_and_is_named(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx, lambda values: values.update({TEXAS: []}))
    save_weeks(ctx, weeks)
    check = build(ctx)["dq_unemployment_series"]
    assert not check.passed
    assert "50 of 51" in check.detail
    assert "missing: TX" in check.detail


def test_yearly_averages_are_left_out(ctx: Context, weeks: list[str]) -> None:
    average = {"year": "2020", "period": "M13", "value": "5.0", "footnotes": [{}]}
    save_response(ctx, lambda values: values[TEXAS].append(average))
    save_weeks(ctx, weeks)
    assert failed(build(ctx)) == {"dq_unemployment_months"}
    assert ctx.tables.read(BLS_TABLE).where("period = 'M13'").count() == 1
    assert ctx.tables.read(UNEMPLOYMENT_TABLE).count() == 51 * 234


def test_wrong_rates_block(ctx: Context, weeks: list[str]) -> None:
    def edit(values: Series) -> None:
        for month, value in enumerate(["n/a", "1,5", "12345.6", "-0.1", "100.1"], start=1):
            edit_value(TEXAS, 2021, month, value)(values)

    save_response(ctx, edit)
    save_weeks(ctx, weeks)
    check = build(ctx)["dq_unemployment_values"]
    assert (check.severity, check.passed, check.failed) == (BLOCK, False, 5)
    assert "part-1.json" in check.detail


def test_a_wrong_period_and_a_double_month_block(ctx: Context, weeks: list[str]) -> None:
    def edit(values: Series) -> None:
        values[TEXAS][0]["period"] = "S01"
        values[TEXAS].append(dict(values[TEXAS][5]))

    save_response(ctx, edit)
    save_weeks(ctx, weeks)
    checks = build(ctx)
    assert checks["dq_unemployment_values"].failed == 1
    assert checks["dq_unemployment_unique"].failed == 1
    assert "TX 2026-01-01" in checks["dq_unemployment_unique"].detail


# --- Gaps and errors in the mortgage rate file ---


def change_week(weeks: list[str], day: str, *lines: str) -> list[str]:
    position = next(number for number, line in enumerate(weeks) if line.startswith(day))
    return [*weeks[:position], *lines, *weeks[position + 1 :]]


@pytest.mark.tc(42)
def test_a_week_that_ends_on_wednesday_is_kept(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_weeks(ctx, change_week(weeks, "2021-04-01", "2021-03-31,3.18"))
    assert failed(build(ctx)) == {"dq_unemployment_months"}
    row = ctx.tables.read(MORTGAGE_TABLE).where("week_date = '2021-03-31'").first()
    assert row["mortgage_rate"] == Decimal("3.180")


def test_wrong_weeks_block(ctx: Context, weeks: list[str]) -> None:
    wrong = ["2021-04-01,abc", "2021-04-01,3,18", "2021-04-01", "2021-02-30,3.18", "2021,3.18", "", "2021-04-01,-3.18"]
    save_response(ctx)
    save_weeks(ctx, change_week(weeks, "2021-04-01", *wrong))
    check = build(ctx)["dq_mortgage_rate_values"]
    assert (check.severity, check.passed, check.failed) == (BLOCK, False, len(wrong))


def test_a_double_week_blocks(ctx: Context, weeks: list[str]) -> None:
    save_response(ctx)
    save_weeks(ctx, change_week(weeks, "2021-04-01", "2021-04-01,3.18", "2021-04-01,3.19"))
    check = build(ctx)["dq_mortgage_rate_unique"]
    assert not check.passed
    assert "2021-04-01" in check.detail


@pytest.mark.tc(42)
def test_weeks_and_months_without_a_rate_are_listed(ctx: Context, weeks: list[str]) -> None:
    lines = [line for line in weeks if not line.startswith("2012-03")]
    save_response(ctx)
    save_weeks(ctx, change_week(change_week(lines, "2021-04-01", "2021-04-01,"), "2021-04-08", "2021-04-08,."))
    checks = build(ctx)
    assert failed(checks) == {"dq_unemployment_months", "dq_mortgage_rate_months", "dq_mortgage_rate_weeks"}
    assert "1 of 234 months without a rate: 2012-03" in checks["dq_mortgage_rate_months"].detail
    weeks_detail = checks["dq_mortgage_rate_weeks"].detail
    assert "2021-04-01 (no value), 2021-04-08 (no value), between 2012-02-23 and 2012-04-05" in weeks_detail
    reasons = ctx.tables.read(MORTGAGE_TABLE).where("mortgage_rate IS NULL").select("missing_reason").collect()
    assert [row["missing_reason"] for row in reasons] == ["not_published"] * 2


def test_a_shorter_period_in_the_settings_is_respected(ctx: Context, weeks: list[str]) -> None:
    ctx.settings = dataclasses.replace(ctx.settings, data_cut_off=date(2025, 9, 30))
    save_response(ctx)
    save_weeks(ctx, weeks)
    assert failed(build(ctx)) == set()
