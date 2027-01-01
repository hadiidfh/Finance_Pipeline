"""From the source files to Bronze: check-files, produce and load-bronze with --source files.

The same path through Kafka and S3 storage is in test_containers.py.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

import crp.bronze.load_bronze as load_bronze
import crp.producer.produce as produce
from conftest import context_in
from crp.checks.records import DQ_RESULT, RECONCILIATION, SOURCE_MANIFEST
from crp.common.context import Context, TaskResult
from crp.common.errors import CheckFailed, PipelineError, UsageError
from crp.producer import check_files
from crp.producer.add_raw import add_raw
from crp.producer.channels import FileChannel, messages_folder

MakeContext = Callable[..., Context]
ORIGINATION, PERFORMANCE = "bronze.loan_origination_raw", "bronze.loan_performance_raw"
RAW_2007 = "raw/freddie_mac/release=48/vintage=2007"


@pytest.fixture(scope="module")
def loaded(spark: SparkSession, made_up_files: Path, tmp_path_factory: pytest.TempPathFactory) -> Context:
    """All three vintages, sent and loaded once. For tests that only read."""
    ctx = context_in(tmp_path_factory.mktemp("loaded"))
    add_raw(ctx, made_up_files)
    assert produce.run(ctx) == TaskResult(rows_in=6_548, rows_out=6_548)
    assert load_bronze.run(ctx) == TaskResult(rows_out=6_548)
    return ctx


@pytest.fixture
def filled(make_ctx: MakeContext, made_up_files: Path) -> Context:
    """A raw area with all files, and a run for 2007 only (97 and 997 lines), so that a test stays fast."""
    ctx = make_ctx(vintages=(2007,))
    add_raw(ctx, made_up_files)
    return ctx


def raw_path(ctx: Context, relative: str) -> Path:
    return Path(ctx.storage.root) / relative


def messages(ctx: Context, kind: str) -> list[dict]:
    files = sorted(messages_folder(ctx, kind).glob("*.jsonl"))
    return [json.loads(line) for file in files for line in file.read_text(encoding="utf-8").splitlines()]


def failed_checks(ctx: Context) -> list[tuple[str, str]]:
    rows = ctx.tables.read(DQ_RESULT).where(~F.col("passed") & (F.col("run_id") == ctx.run_id))
    return sorted((row["name"], row["detail"]) for row in rows.collect())


def bronze_lines(ctx: Context, table: str) -> dict[tuple[str, int], str]:
    rows = ctx.tables.read(table).select("source_file", "line_no", "raw_line").collect()
    lines = {(row["source_file"], row["line_no"]): row["raw_line"] for row in rows}
    assert len(lines) == len(rows), "a line is stored twice"
    return lines


def lines_of_files(folder: Path, kind: str) -> dict[tuple[str, int], str]:
    return {
        (path.name, number): line
        for path in sorted(folder.glob(f"sample_{kind}_*.txt"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
    }


# ---- add-raw ----


def test_add_raw_is_safe_to_repeat_and_never_replaces_a_file(ctx: Context, own_files: Path) -> None:
    assert add_raw(ctx, own_files) == 9  # six loan files, the mortgage rates and two saved BLS responses
    assert add_raw(ctx, own_files) == 0
    changed = own_files / "sample_orig_2007.txt"
    before = raw_path(ctx, f"{RAW_2007}/{changed.name}").read_bytes()
    shutil.copy(own_files / "changed" / changed.name, changed)
    with pytest.raises(PipelineError, match=r"sample_orig_2007.txt differs from the file in the raw area"):
        add_raw(ctx, own_files)
    assert raw_path(ctx, f"{RAW_2007}/{changed.name}").read_bytes() == before


def test_add_raw_names_every_missing_file(ctx: Context, own_files: Path) -> None:
    (own_files / "sample_perf_2015.txt").unlink()
    (own_files / "weekly,_ending_thursday.csv").unlink()
    with pytest.raises(UsageError, match=r"sample_perf_2015.txt, weekly,_ending_thursday.csv"):
        add_raw(ctx, own_files)
    assert ctx.storage.list_files("raw") == []


# ---- check-files ----


@pytest.mark.tc(34)
def test_good_files_are_accepted(loaded: Context) -> None:
    assert check_files.run(loaded).rows_in == 6_548
    assert failed_checks(loaded) == []


@pytest.mark.tc(12)
def test_one_run_reports_every_problem(ctx: Context, made_up_files: Path) -> None:
    add_raw(ctx, made_up_files)
    filled = ctx
    shutil.copy(made_up_files / "bad" / "sample_perf_2007.txt", raw_path(filled, RAW_2007))
    raw_path(filled, "raw/freddie_mac/release=48/vintage=2015/sample_orig_2015.txt").unlink()
    raw_path(filled, "raw/freddie_mac/release=48/vintage=2020/sample_perf_2020.txt").write_bytes(b"")
    raw_path(filled, "raw/fred/mortgage_rate/weekly,_ending_thursday.csv").write_bytes(b"DATE,RATE\n2007-01-04,6.18\n")
    with pytest.raises(CheckFailed, match="4 blocking checks of layer raw failed"):
        check_files.run(filled)
    found = failed_checks(filled)
    assert [name for name, _ in found] == ["dq_field_count", "dq_field_count", "file_present", "mortgage_rate_header"]
    texts = " / ".join(text for _, text in found)
    assert "sample_perf_2007.txt: 1 of 997 lines are not text with 35 fields, the first is line 499" in texts
    assert "sample_perf_2020.txt: the file is empty" in texts
    assert "sample_orig_2015.txt: the file is missing in the raw area" in texts
    assert "no weeks below the header observation_date,MORTGAGE30US" in texts


@pytest.mark.tc(12)
def test_a_file_with_a_wrong_layout_sends_nothing(filled: Context, made_up_files: Path) -> None:
    shutil.copy(made_up_files / "bad" / "sample_perf_2007.txt", raw_path(filled, RAW_2007))
    with pytest.raises(CheckFailed, match="The whole file is rejected and nothing is sent"):
        produce.run(filled)
    assert messages(filled, "performance") == []


# ---- produce ----


@pytest.mark.tc(12)
def test_every_line_becomes_one_message(loaded: Context, made_up_files: Path) -> None:
    for kind, name in (("origination", "orig"), ("performance", "perf")):
        sent = {(m["source_file"], m["line_no"]): m["raw_line"] for m in messages(loaded, kind)}
        assert sent == lines_of_files(made_up_files, name)
    first = messages(loaded, "performance")[0]
    assert list(first) == ["key", "raw_line", "source_file", "line_no", "release", "vintage", "run_id"]
    assert first["key"] == f"48|2007|performance|{first['line_no']}"


def test_months_arrive_oldest_first(loaded: Context) -> None:
    for vintage in loaded.vintages:
        sent = [m["raw_line"].split("|")[1] for m in messages(loaded, "performance") if m["vintage"] == vintage]
        readable = [month for month in sent if month.isdigit() and month[4:] <= "12"]
        assert readable == sorted(readable)
        # Lines without a readable month are sent too, at the end. Silver puts them in quarantine.
        assert sent[: len(readable)] == readable


def test_the_manifest_counts_every_month(loaded: Context) -> None:
    rows = loaded.tables.read(SOURCE_MANIFEST).collect()
    files = [row for row in rows if row["status"] == "sending"]
    assert len(files) == 6
    for row in files:
        months = [r for r in rows if r["status"] == "sent" and r["source_file"] == row["source_file"]]
        assert sum(r["messages_sent"] for r in months) == sum(r["lines"] for r in months) == row["lines"]
        assert {r["checksum"] for r in months} == {row["checksum"]}
        assert len({r["report_month"] for r in months}) == len(months)


@pytest.mark.parametrize("interrupted", [False, True])
def test_a_changed_file_is_blocked(
    filled: Context, make_ctx: MakeContext, made_up_files: Path, monkeypatch: pytest.MonkeyPatch, interrupted: bool
) -> None:
    """R4: the same name with other content. Without this check, Bronze would silently keep the old lines."""
    if interrupted:
        with monkeypatch.context() as patch:
            patch.setattr(FileChannel, "confirm", lambda _: (_ for _ in ()).throw(OSError("disk is full")))
            with pytest.raises(OSError, match="disk is full"):
                produce.run(filled)
    else:
        produce.run(filled)
    shutil.copy(made_up_files / "changed" / "sample_orig_2007.txt", raw_path(filled, RAW_2007))
    later = make_ctx(run_id="test-2", vintages=(2007,))
    with pytest.raises(CheckFailed, match="run test-1 sent a file with this name but other content"):
        check_files.run(later)
    sent = len(messages(later, "origination"))
    with pytest.raises(CheckFailed, match="other content"):
        produce.run(later)
    assert len(messages(later, "origination")) == sent


def test_an_interrupted_file_is_not_visible_to_the_loader(
    filled: Context, make_ctx: MakeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    months = iter([False] * 20 + [True])
    confirm = FileChannel.confirm

    def fail_later(channel: FileChannel) -> int:
        if next(months, False):
            raise OSError("disk is full")
        return confirm(channel)

    with monkeypatch.context() as patch:
        patch.setattr(FileChannel, "confirm", fail_later)
        with pytest.raises(OSError, match="disk is full"):
            produce.run(filled)
    assert messages(filled, "performance") == []
    later = make_ctx(run_id="test-2", vintages=(2007,))
    produce.run(later)
    load_bronze.run(later)
    assert later.tables.read(PERFORMANCE).count() == 997


# ---- load-bronze ----


@pytest.mark.tc(11)
def test_bronze_holds_every_line_unchanged(loaded: Context, made_up_files: Path) -> None:
    assert bronze_lines(loaded, ORIGINATION) == lines_of_files(made_up_files, "orig")
    assert bronze_lines(loaded, PERFORMANCE) == lines_of_files(made_up_files, "perf")
    comparisons = loaded.tables.read(RECONCILIATION)
    assert (comparisons.count(), comparisons.where("passed").count()) == (12, 12)


def test_the_raw_files_are_never_changed(loaded: Context, made_up_files: Path) -> None:
    for path in raw_path(loaded, "raw/freddie_mac").rglob("*.txt"):
        assert path.read_bytes() == (made_up_files / path.name).read_bytes()


@pytest.mark.tc(37)
def test_a_file_sent_twice_adds_nothing(filled: Context, make_ctx: MakeContext) -> None:
    """Both copies wait in one batch, and a third one arrives later."""
    produce.run(filled)
    second = make_ctx(run_id="test-2", vintages=(2007,))
    produce.run(second)
    load_bronze.run(second)
    first_load = bronze_lines(second, PERFORMANCE)
    third = make_ctx(run_id="test-3", vintages=(2007,))
    produce.run(third)
    load_bronze.run(third)
    assert third.tables.read(ORIGINATION).count() == 97
    assert bronze_lines(third, PERFORMANCE) == first_load
    assert len(first_load) == 997


@pytest.mark.tc(37)
def test_a_step_repeated_in_the_same_run_counts_once(filled: Context) -> None:
    """Airflow and the retry after a connection error start the same step again with the same run."""
    assert produce.run(filled) == produce.run(filled) == TaskResult(rows_in=1_094, rows_out=1_094)
    assert load_bronze.run(filled) == load_bronze.run(filled) == TaskResult(rows_out=1_094)


@pytest.mark.tc(37)
def test_a_load_that_stops_halfway_can_be_repeated(filled: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    """The rows are stored, but the position in the topic is not. The next load reads the same messages again."""
    produce.run(filled)
    store = load_bronze.store_new_lines

    def store_and_stop(batch: object, target: str) -> None:
        store(batch, target)
        raise RuntimeError("the power is gone")

    with monkeypatch.context() as patch:
        patch.setattr(load_bronze, "store_new_lines", store_and_stop)
        with pytest.raises(Exception, match="the power is gone"):
            load_bronze.run(filled)
    assert filled.tables.read(ORIGINATION).count() == 97
    load_bronze.run(filled)
    assert (filled.tables.read(ORIGINATION).count(), filled.tables.read(PERFORMANCE).count()) == (97, 997)


def test_a_lost_checkpoint_reads_everything_again(filled: Context) -> None:
    produce.run(filled)
    load_bronze.run(filled)
    shutil.rmtree(filled.settings.folders.work / "checkpoints")
    load_bronze.run(filled)
    assert filled.tables.read(PERFORMANCE).count() == 997


def test_lost_messages_stop_the_run(filled: Context) -> None:
    """CTL-01: lines in the file = messages = rows in Bronze."""
    produce.run(filled)
    next(messages_folder(filled, "performance").glob("*.jsonl")).unlink()
    with pytest.raises(CheckFailed, match=r"messages and Bronze for 2007 sample_perf_2007.txt"):
        load_bronze.run(filled)
    wrong = filled.tables.read(RECONCILIATION).where("not passed").collect()
    assert [(row["left_value"], row["right_value"]) for row in wrong] == [(997, 0)]


def test_loading_without_sending_stops_the_run(filled: Context, make_ctx: MakeContext) -> None:
    with pytest.raises(CheckFailed, match=r"ops.source_manifest does not exist yet. Run the earlier steps first"):
        load_bronze.run(filled)
    produce.run(filled)
    with pytest.raises(CheckFailed, match="lines and messages for 2007 origination 2007"):
        load_bronze.run(make_ctx(run_id="test-2", vintages=(2007,)))


def test_an_unreadable_message_stores_nothing(filled: Context) -> None:
    produce.run(filled)
    file = next(messages_folder(filled, "origination").glob("*.jsonl"))
    file.write_text(file.read_text(encoding="utf-8") + '{"key": "48|2007|orig\n', encoding="utf-8")
    with pytest.raises(Exception, match=r"(?i)not.?null"):
        load_bronze.run(filled)
    assert filled.tables.read(ORIGINATION).count() == 0


def test_a_missing_loan_stops_the_run(filled: Context) -> None:
    path = raw_path(filled, f"{RAW_2007}/sample_orig_2007.txt")
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[1:]))
    produce.run(filled)
    with pytest.raises(CheckFailed, match="dq_loan_count: 93 distinct loans, expected 94"):
        load_bronze.run(filled)


def test_other_vintages_stay_when_one_is_loaded(filled: Context, make_ctx: MakeContext, made_up_files: Path) -> None:
    produce.run(filled)
    load_bronze.run(filled)
    only_2015 = make_ctx(run_id="test-2", vintages=(2015,))
    add_raw(only_2015, made_up_files)
    produce.run(only_2015)
    assert load_bronze.run(only_2015).rows_out == 209 + 2_458
    counts = dict(only_2015.tables.read(PERFORMANCE).groupBy("vintage").count().collect())
    assert counts == {2007: 997, 2015: 2_458}
