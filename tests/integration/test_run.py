"""Complete runs: what is recorded, what happens after a failure, and that a second run changes nothing."""

import hashlib
import shutil
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

import crp.gold.build_measures as build_measures
from conftest import MakeContext
from crp.checks import gates
from crp.checks.check import BLOCK, Check, run_checks
from crp.checks.close_run import WHOLE_RUN
from crp.checks.kpis import record_kpis
from crp.checks.records import DQ_RESULT, RUN_INPUT, RUN_LOG
from crp.common.context import Context
from crp.common.errors import CheckFailed, PipelineError
from crp.export import export
from crp.gold import build_dimensions
from crp.gold.grains import DIMENSIONS, ECONOMY, LOAN_FACTS, MEASURES
from crp.silver import build_silver
from crp.tasks import TASKS, is_built, run_all, run_task
from stored import RUN_COLUMNS, content

BRONZE = ("loan_origination_raw", "loan_performance_raw", "bls_unemployment_raw", "fred_mortgage_raw")
SILVER = ("loan_origination", "loan_performance", "quarantine", "state_unemployment", "mortgage_rate_week")
TABLES = [
    *(f"bronze.{name}" for name in BRONZE),
    *(f"silver.{name}" for name in SILVER),
    *(f"gold.{name}" for name in (*DIMENSIONS, *LOAN_FACTS, *ECONOMY, *MEASURES)),
    *(f"gold.{name.replace('agg_', 'pub_')}" for name in MEASURES),
]


def steps_of(ctx: Context) -> dict[str, str]:
    rows = ctx.tables.read(RUN_LOG).where(F.col("run_id") == ctx.run_id).orderBy("recorded_at").collect()
    return {row["task"]: row["status"] for row in rows}


def kpis_of(ctx: Context) -> dict[str, tuple[bool | None, str]]:
    rows = ctx.tables.read(DQ_RESULT).where((F.col("run_id") == ctx.run_id) & (F.col("kind") == "kpi"))
    return {row["name"]: (row["passed"], row["detail"]) for row in rows.orderBy("recorded_at").collect()}


def exported(ctx: Context) -> dict[str, list[str]]:
    """Return the rows of the exported measures and dimensions, without the columns that differ between runs."""
    folder = ctx.settings.folders.export
    files = [path for name in ("dim_*", "agg_*", "pub_*") for path in folder.rglob(f"{name}.parquet")]
    tables = {path.relative_to(folder).as_posix(): pq.read_table(path) for path in files}
    return {
        name: [repr(row) for row in table.drop_columns(set(RUN_COLUMNS) & set(table.column_names)).to_pylist()]
        for name, table in tables.items()
    }


def test_every_step_is_built() -> None:
    assert [name for name in TASKS if not is_built(name)] == []


@pytest.mark.tc(32)
def test_every_step_is_recorded(built: Context) -> None:
    rows = built.tables.read(RUN_LOG).where("run_id = 'built-1'").orderBy("recorded_at").collect()
    # The last step writes the row of the whole run before its own.
    steps = [*(name for name in TASKS if name != "close-run"), WHOLE_RUN, "close-run"]
    assert [(row["task"], row["status"]) for row in rows] == [(name, "succeeded") for name in steps]
    assert {(row["vintages"], row["mode"], row["source"]) for row in rows} == {("2015,2020", "full", "files")}
    assert all(row["duration_seconds"] is not None and row["finished_at"] >= row["started_at"] for row in rows)


@pytest.mark.tc(32)
def test_the_targets_of_the_requirements(built: Context, make_copy: MakeContext) -> None:
    kpis = kpis_of(built)
    assert {name: passed for name, (passed, _) in kpis.items()} == {
        "KPI-01": True,
        "KPI-02": None,  # there is no earlier run with the same files
        "KPI-03": True,
        "KPI-04": True,
        "KPI-05": True,
    }
    assert kpis["KPI-03"][1] == "3 of 3 vintages are loaded and reconciled (2007, 2015, 2020)"
    # After the first run, one vintage of three was there.
    first = kpis_of(make_copy(run_id="built-0"))
    assert (first["KPI-03"][0], first["KPI-04"][0]) == (False, False)
    assert first["KPI-01"][0]


@pytest.mark.tc(5)
@pytest.mark.tc(20)
def test_every_result_leads_to_its_source_files(built: Context) -> None:
    """Measure -> run -> files, with the checksum of the raw file and the run that loaded it."""
    raw = [path for path in (Path(built.storage.root) / "raw").rglob("*") if path.is_file()]
    # The saved BLS answers of different days have the same names, so their folder is a part of the name.
    names = {path: f"{path.parent.name}/{path.name}" if path.suffix == ".json" else path.name for path in raw}
    checksums = {name: hashlib.sha256(path.read_bytes()).hexdigest() for path, name in names.items()}
    files = built.tables.read(RUN_INPUT).where("run_id = 'built-1'").collect()
    assert Counter(row["file_type"] for row in files) == {
        "origination": 3,
        "performance": 3,
        "unemployment": 2,  # 51 series, at most 50 in one answer
        "mortgage_rate": 1,
    }
    assert {row["source_file"]: row["checksum"] for row in files}.items() <= checksums.items()
    loaded_by = {row["vintage"]: row["loaded_by_run_id"] for row in files if row["vintage"]}
    assert loaded_by == {2007: "built-0", 2015: "built-1", 2020: "built-1"}


@pytest.mark.tc(21)
@pytest.mark.tc(40)
def test_a_failure_keeps_the_export_and_the_next_run_repairs_everything(
    built: Context, make_copy: MakeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = exported(built)
    assert len(before) == 2 * 4 + 2 * len(MEASURES)

    # A run stops when some measures are new and the others are not.
    stopped = make_copy(run_id="stopped", vintages=(2015,), mode="measures-only")
    read_file = build_measures.select_from_file

    def fail_at_the_fourth(ctx: Context, name: str) -> DataFrame:
        if name == "gold/agg_exit":
            raise OSError("no space left on device")
        return read_file(ctx, name)

    with monkeypatch.context() as patch:
        patch.setattr(build_measures, "select_from_file", fail_at_the_fourth)
        with pytest.raises(OSError, match="no space left"):
            run_all(stopped)
    assert steps_of(stopped) == {
        "build-dimensions": "succeeded",
        "build-facts": "succeeded",
        "build-measures": "failed",
        "close-run": "failed",
        WHOLE_RUN: "failed",
    }
    log = stopped.tables.read(RUN_LOG).where(f"run_id = 'stopped' AND task = '{WHOLE_RUN}'").first()
    assert log["error"] == "failed: build-measures; not run: check-gold, build-public, export"
    assert exported(stopped) == before
    # Somebody who starts the export by hand gets no mixture of two runs.
    with pytest.raises(PipelineError, match="must come from one run, found: built-1, stopped"):
        run_task(make_copy(run_id="by-hand"), "export")
    assert exported(stopped) == before

    # A complete run of all vintages with the same files gives what two separate runs gave before.
    repeated = make_copy(run_id="repeated")
    run_all(repeated)
    different = [table for table in TABLES if content(repeated, table) != content(built, table)]
    assert different == []
    assert exported(repeated) == before
    passed, detail = kpis_of(repeated)["KPI-02"]
    assert passed, detail
    assert "with the same files. Target 0" in detail


@pytest.mark.tc(40)
def test_everything_can_be_built_again_from_the_raw_files(built: Context, ctx: Context) -> None:
    """Tables, messages, reading positions and the export are lost (DR-07). Only the raw area is left."""
    shutil.copytree(Path(built.storage.root) / "raw", Path(ctx.storage.root) / "raw")
    run_all(ctx)
    assert [table for table in TABLES if content(ctx, table) != content(built, table)] == []
    assert exported(ctx) == exported(built)


def test_a_run_without_input_files_stops_at_once(ctx: Context) -> None:
    with pytest.raises(CheckFailed, match="7 blocking checks of layer raw failed"):
        run_all(ctx)
    assert steps_of(ctx) == {"check-files": "failed", "close-run": "failed", WHOLE_RUN: "failed"}
    assert not ctx.settings.folders.export.exists()
    assert not ctx.tables.exists("bronze.loan_origination_raw")


# ---- A step that is started alone, or --mode measures-only, cannot go around a failed check ----


def failing_check(_: Context) -> list[Check]:
    return [Check("made_up_check", "R0", BLOCK, passed=False, detail="made-up problem")]


def test_silver_needs_a_complete_bronze(make_copy: MakeContext, ctx: Context) -> None:
    with pytest.raises(CheckFailed, match="Bronze is not complete for 2007, 2015, 2020"):
        run_task(ctx, "build-silver")
    later = make_copy(run_id="later", vintages=(2015,))
    wrong = {"name": "dq_loan_count", "vintage": 2015, "severity": BLOCK, "passed": False}
    gates.add_records(later, DQ_RESULT, [wrong])
    versions = {name: later.tables.version(f"silver.{name}") for name in SILVER}
    with pytest.raises(CheckFailed, match="Bronze is not complete for 2015"):
        run_task(later, "build-silver")
    assert {name: later.tables.version(f"silver.{name}") for name in SILVER} == versions


def test_an_interrupted_build_of_silver_never_reaches_gold(
    make_copy: MakeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped = make_copy(run_id="stopped", vintages=(2015,))

    def stop(*_: object) -> None:
        raise OSError("no space left on device")

    monkeypatch.setattr(stopped.tables, "replace_vintages", stop)
    with pytest.raises(OSError, match="no space left"):
        build_silver.run(stopped)
    # The other vintages are not part of the new run, but the measures would show 2015 too.
    measures = make_copy(run_id="measures", vintages=(2007,), mode="measures-only")
    with pytest.raises(CheckFailed, match="Silver has not passed check-silver for 2015"):
        run_all(measures)
    assert steps_of(measures) == {"build-dimensions": "failed", "close-run": "failed", WHOLE_RUN: "failed"}


def test_silver_that_failed_a_check_never_reaches_gold(make_copy: MakeContext, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = make_copy(run_id="failed", vintages=(2020,))
    gates.mark_silver(ctx, passed=False)  # what build-silver does first
    monkeypatch.setattr("crp.checks.check_silver.SILVER_CHECKS", [failing_check])
    with pytest.raises(CheckFailed, match="made_up_check"):
        run_task(ctx, "check-silver")
    with pytest.raises(CheckFailed, match="Silver has not passed check-silver for 2020"):
        build_dimensions.run(ctx)


def test_measures_that_failed_a_check_are_never_exported(make_copy: MakeContext) -> None:
    ctx = make_copy(run_id="built-1")
    with pytest.raises(CheckFailed, match="made_up_check"):
        run_checks(ctx, "gold", [failing_check])
    before = exported(ctx)
    with pytest.raises(CheckFailed, match="Nothing is exported: run built-1 has failed blocking checks: made_up_check"):
        export.run(ctx)
    assert exported(ctx) == before


def test_measures_without_a_check_are_never_exported(built: Context) -> None:
    with pytest.raises(CheckFailed, match="check-gold has not checked the measures of run nobody"):
        gates.require_checked_gold(built, "nobody")


def test_a_check_that_could_not_run_is_replaced_when_the_step_is_repeated(make_copy: MakeContext) -> None:
    """Too little memory, for example. A repeated step for fewer vintages is not enough."""
    problems = [MemoryError("not enough memory")]

    def made_up_function(ctx: Context) -> list[Check]:
        for problem in problems:
            raise problem
        return [Check("made_up_check", "R0", BLOCK, True, "all is well", vintage=vintage) for vintage in ctx.vintages]

    ctx = make_copy(run_id="built-1")
    with pytest.raises(CheckFailed, match="made_up_function: The check could not run"):
        run_checks(ctx, "gold", [made_up_function])
    problems.clear()
    run_checks(make_copy(run_id="built-1", vintages=(2015,)), "gold", [made_up_function])
    with pytest.raises(CheckFailed, match="Nothing is exported: run built-1 has failed blocking checks: made_up_func"):
        gates.require_checked_gold(ctx, "built-1")
    run_checks(ctx, "gold", [made_up_function])
    gates.require_checked_gold(ctx, "built-1")
    record_kpis(ctx)
    assert kpis_of(ctx)["KPI-01"][0] is True


def test_a_repeated_step_replaces_its_results_in_the_export(make_copy: MakeContext) -> None:
    """Airflow repeats a failed step with the same run identifier. The report shows the last result only."""
    ctx = make_copy(run_id="built-1")
    results = {"gold": failing_check, "again": lambda _: [Check("made_up_check", "R0", BLOCK, True, "all is well")]}
    with pytest.raises(CheckFailed):
        run_checks(ctx, "gold", [results["gold"]])
    record_kpis(ctx)
    assert kpis_of(ctx)["KPI-01"][0] is False
    run_checks(ctx, "gold", [results["again"]])
    export.run(ctx)
    rows = pq.read_table(ctx.settings.folders.export / "private" / "dq_result.parquet").to_pylist()
    own = [row for row in rows if row["run_id"] == "built-1"]
    assert [(row["passed"], row["detail"]) for row in own if row["name"] == "made_up_check"] == [(True, "all is well")]
    assert [row["passed"] for row in own if row["name"] == "KPI-01"] == [True]
    stored = ctx.tables.read(DQ_RESULT).where("name = 'KPI-01' AND run_id = 'built-1'").count()
    record_kpis(ctx)
    assert ctx.tables.read(DQ_RESULT).where("name = 'KPI-01' AND run_id = 'built-1'").count() == stored == 3
