"""The exported files: complete, equal to the tables, without loans, replaced only after success (TSK-12, TSK-17)."""

import re
import shutil
from collections.abc import Iterable
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

import made_up_gold
from conftest import context_in
from crp.common.context import Context
from crp.common.errors import CheckFailed, PipelineError
from crp.export import build_public, export
from made_up_gold import EARLIER_RUN, LOAN_ID

DIMENSIONS = {"dim_segment", "dim_month", "dim_state", "dim_exit_code"}
MEASURES = {
    "delinquency_month",
    "default_curve",
    "loss_segment",
    "exit",
    "default_outcome",
    "forbearance_year",
    "state_month",
}
RUN_RECORDS = {"dq_result", "reconciliation_result", "run_log", "source_manifest", "run_input"}
LOAN_ID_PATTERN = re.compile(r"[FA]\d{2}Q[1-4]\d{7}")


def build(ctx: Context) -> None:
    made_up_gold.write_measures(ctx)
    made_up_gold.write_dimensions(ctx)
    made_up_gold.write_run_records(ctx)
    build_public.run(ctx)


@pytest.fixture(scope="module")
def exported(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> Context:
    ctx = context_in(tmp_path_factory.mktemp("exported"))
    build(ctx)
    export.run(ctx)
    return ctx


@pytest.fixture
def copy(exported: Context, tmp_path: Path, forget_tables: None) -> Context:
    """The same tables and the same export in folders that the test may change."""
    ctx = context_in(tmp_path / "copy")
    shutil.copytree(exported.storage.root, ctx.storage.root)
    shutil.copytree(exported.settings.folders.export, ctx.settings.folders.export)
    return ctx


def read_export(ctx: Context) -> dict[str, pa.Table]:
    folder = ctx.settings.folders.export
    return {
        path.relative_to(folder).with_suffix("").as_posix(): pq.read_table(path) for path in folder.rglob("*.parquet")
    }


def rows_of(table: pa.Table, without: Iterable[str] = ()) -> list[dict]:
    return table.drop_columns([name for name in without if name in table.column_names]).to_pylist()


@pytest.mark.tc(36)
def test_each_folder_holds_exactly_the_allowed_files(exported: Context) -> None:
    folder = exported.settings.folders.export
    found = {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}
    private = DIMENSIONS | RUN_RECORDS | {"run_info"} | {f"agg_{name}" for name in MEASURES}
    public = DIMENSIONS | {"run_info"} | {f"pub_{name}" for name in MEASURES}
    assert found == {f"private/{name}.parquet" for name in private} | {f"public/{name}.parquet" for name in public}


@pytest.mark.tc(20)
def test_the_files_equal_the_tables(exported: Context) -> None:
    files = read_export(exported)
    for name in sorted(files):
        table = name.partition("/")[2]
        if table in RUN_RECORDS or table == "run_info":
            continue
        stored = exported.tables.read(f"gold.{table}").toArrow()
        assert files[name].schema.names == stored.schema.names
        assert files[name].schema.types == stored.schema.types
        assert sorted(map(repr, rows_of(files[name]))) == sorted(map(repr, rows_of(stored))), name


def test_money_stays_decimal(exported: Context) -> None:
    schema = read_export(exported)["private/agg_loss_segment"].schema
    assert schema.field("numerator").type == pa.decimal128(18, 2)
    assert schema.field("value").type == pa.decimal128(18, 6)


def test_no_file_holds_a_loan(exported: Context) -> None:
    assert exported.tables.read("gold.dim_loan").first()["loan_id"] == LOAN_ID
    for name, table in read_export(exported).items():
        assert not {"loan_id", "loan_key"} & set(table.column_names), name
        for row in table.to_pylist():
            assert not LOAN_ID_PATTERN.search(repr(row)), name


@pytest.mark.tc(20)
def test_every_measure_leads_to_its_source_files(exported: Context) -> None:
    files = read_export(exported)
    runs = {row["run_id"] for name, table in files.items() if "/agg_" in name for row in table.to_pylist()}
    assert runs == {"test-1"}
    loaded_by = {row["loaded_by_run_id"] for row in files["private/run_input"].to_pylist() if row["run_id"] in runs}
    sent = {row["run_id"]: row["source_file"] for row in files["private/source_manifest"].to_pylist()}
    assert sent == {EARLIER_RUN: "earlier-run.txt", "test-1": "test-1.txt"}
    assert loaded_by == set(sent)
    for name in RUN_RECORDS:
        assert {row["run_id"] for row in files[f"private/{name}"].to_pylist()} <= {"test-1", EARLIER_RUN}


@pytest.mark.tc(20)
def test_both_versions_say_where_they_come_from(exported: Context) -> None:
    files = read_export(exported)
    assert files["private/run_info"] == files["public/run_info"]
    (info,) = files["public/run_info"].to_pylist()
    assert (info["run_id"], info["release"], info["data_cut_off"]) == ("test-1", "48", date(2026, 6, 30))
    assert "not all US mortgages" in info["scope_text"]
    assert "loan age 60 months" in info["default_text"]
    assert "before January 2014" in info["forbearance_text"]
    assert "March 2020 to October 2023" in info["forbearance_text"]
    assert "not proof of a cause" in info["economy_text"]
    assert "17 November 2022" in info["economy_text"]
    assert "fewer than 100 loans" in info["low_observations_text"]
    assert info["hidden_text"] == "hidden: too few loans"
    assert not any("{" in text for name, text in info.items() if name.endswith("_text"))


@pytest.mark.tc(20)
def test_two_runs_give_the_same_files(exported: Context, copy: Context) -> None:
    second = context_in(copy.settings.folders.export.parents[2], run_id="test-2")
    made_up_gold.write_measures(second)
    made_up_gold.write_run_records(second)
    build_public.run(second)
    export.run(second)
    one, two = read_export(exported), read_export(second)
    assert one.keys() == two.keys()
    for name in one:
        if name.partition("/")[2] not in RUN_RECORDS:
            # In the same order too.
            changing = ("run_id", "created_at")
            assert rows_of(one[name], changing) == rows_of(two[name], changing), name


# ---- A failure keeps the last export ----


@pytest.fixture
def proven(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leave the proof out, to save time. It is tested below and in tests/sql/test_public_tables.py."""
    monkeypatch.setattr(export, "find_leaks", lambda _: [])


def fail_at_file(number: int, monkeypatch: pytest.MonkeyPatch) -> None:
    write, written = pq.write_table, []

    def write_or_fail(table: pa.Table, path: Path) -> None:
        written.append(path)
        if len(written) == number:
            raise OSError("made-up error: disk is full")
        write(table, path)

    monkeypatch.setattr(pq, "write_table", write_or_fail)


@pytest.mark.tc(20)
@pytest.mark.usefixtures("proven")
def test_a_failure_while_writing_keeps_the_last_export(copy: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    before = read_export(copy)
    # The private version is complete by then, the public one is not.
    with monkeypatch.context() as patch:
        fail_at_file(20, patch)
        with pytest.raises(OSError, match="disk is full"):
            export.run(copy)
    assert read_export(copy) == before
    export.run(copy)
    assert read_export(copy).keys() == before.keys()
    assert [path.name for path in copy.settings.folders.export.parent.glob("export*")] == ["export"]


@pytest.mark.tc(20)
@pytest.mark.usefixtures("proven")
def test_a_wrong_file_is_found_before_the_swap(copy: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    before = read_export(copy)
    write, mistakes = pq.write_table, ["leave the file out", "leave a row out"]

    def write_wrong(table: pa.Table, path: Path) -> None:
        if path.name != "pub_exit.parquet":
            write(table, path)
        elif mistakes.pop() == "leave a row out":
            write(table.slice(1), path)

    monkeypatch.setattr(pq, "write_table", write_wrong)
    for problem in (r"pub_exit.parquet has \d+ rows, the table has", "missing or unknown files: pub_exit"):
        with pytest.raises(PipelineError, match=problem):
            export.run(copy)
        assert read_export(copy) == before


@pytest.mark.tc(36)
def test_a_version_that_is_not_proven_is_not_exported(copy: Context) -> None:
    """export can be started alone, so it does not trust that build-public has succeeded."""
    before = read_export(copy)
    table = copy.tables.read("gold.pub_loss_segment")
    copy.tables.replace("gold.pub_loss_segment", table.withColumn("is_hidden", F.lit(False)))
    with pytest.raises(CheckFailed, match="Nothing is exported, the public version is not proven"):
        export.run(copy)
    assert read_export(copy) == before


def test_measures_of_two_runs_are_not_exported(copy: Context) -> None:
    before = read_export(copy)
    newer = context_in(copy.settings.folders.export.parents[2], run_id="test-2")
    made_up_gold.write_measures(newer)
    with pytest.raises(PipelineError, match="must come from one run, found: test-1, test-2"):
        export.run(newer)
    assert read_export(copy) == before
