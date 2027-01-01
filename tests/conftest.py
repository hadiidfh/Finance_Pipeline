"""Shared by all tests: the made-up files, one Spark session, and one complete run of the pipeline.

Starting Spark takes about 10 seconds and the complete runs some minutes, so both happen once per test session.
"""

import contextlib
import json
import os
import shutil
import signal
import socket
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from pyspark.sql import SparkSession

import make_fixture
from crp.common import interrupt
from crp.common.context import Context
from crp.common.settings import load_settings
from crp.common.spark import build_session
from crp.producer.add_raw import add_raw
from crp.tasks import run_all

VINTAGES = (2007, 2015, 2020)
MakeContext = Callable[..., Context]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Give every report the numbers of its test cases."""
    for item in items:
        item.user_properties += [("tc", mark.args[0]) for mark in item.iter_markers("tc")]


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """List the test cases of the Technical Design §8.3 with the results of their tests."""
    results: dict[int, Counter[str]] = defaultdict(Counter)
    for outcome in ("passed", "failed", "error", "skipped"):
        for report in terminalreporter.stats.get(outcome, []):
            # The report of a whole file, for example one that cannot be loaded, has no properties.
            for number in {value for name, value in getattr(report, "user_properties", ()) if name == "tc"}:
                results[number][outcome] += 1
    if results:
        terminalreporter.section("test cases of the Technical Design")
        for number, counts in sorted(results.items()):
            terminalreporter.write_line(
                f"TC-{number:02}  {', '.join(f'{count} {outcome}' for outcome, count in counts.items())}"
            )


def context_in(
    home: Path,
    run_id: str = "test-1",
    vintages: tuple[int, ...] = VINTAGES,
    source: str = "files",
    area: str = "main",
    **options: object,
) -> Context:
    """Return a context whose folders are all below `home`. With source="kafka", the tables are in S3 storage."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CRP_HOME", str(home))
        patch.setenv("CRP_AREA", area)
        return Context(load_settings("dev"), run_id, vintages, source=source, **options)


@pytest.fixture
def press_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], None]]:
    """Press Ctrl+C and catch the interruption, as the library between Python and Spark does."""
    reader, writer = socket.socketpair()
    reader.setblocking(False)
    writer.setblocking(False)
    monkeypatch.setattr(interrupt, "_reader", reader)
    monkeypatch.setattr(interrupt, "_writer", writer)
    interrupt.remember_ctrl_c()
    # A test run in the background ignores Ctrl+C.
    before = signal.signal(signal.SIGINT, signal.default_int_handler)

    def press() -> None:
        with contextlib.suppress(KeyboardInterrupt):
            signal.raise_signal(signal.SIGINT)

    yield press
    signal.signal(signal.SIGINT, before)
    signal.set_wakeup_fd(-1)
    reader.close()
    writer.close()


@pytest.fixture(scope="session")
def made_up_files(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The files of tools/make_fixture.py. Tests that change a file work on a copy."""
    folder = tmp_path_factory.mktemp("made_up_files")
    make_fixture.write_fixture(folder, seed=48)
    return folder


@pytest.fixture(scope="session")
def expected(made_up_files: Path) -> dict[str, Any]:
    """The results that were written by hand for every planted case, not calculated by the pipeline."""
    return json.loads((made_up_files / "expected.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def spark(tmp_path_factory: pytest.TempPathFactory) -> SparkSession:
    """The session that every context of the tests shares. With storage keys it can also reach the S3 storage."""
    settings = context_in(tmp_path_factory.mktemp("spark")).settings
    return build_session(settings, use_s3="CRP_S3_ACCESS_KEY" in os.environ)


@pytest.fixture(scope="session")
def built_home(spark: SparkSession, made_up_files: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder after two runs on the made-up files: first the vintage 2007, then the other two.

    The expected results are those of all vintages, so every test that reads them also proves that vintages can be
    loaded one after another.
    """
    home = tmp_path_factory.mktemp("built")
    add_raw(context_in(home), made_up_files)
    run_all(context_in(home, run_id="built-0", vintages=(2007,)))
    run_all(context_in(home, run_id="built-1", vintages=(2015, 2020)))
    return home


@pytest.fixture
def built(built_home: Path) -> Context:
    """All vintages, loaded and checked. For tests that only read the tables."""
    return context_in(built_home, run_id="built-1")


@pytest.fixture
def forget_tables(spark: SparkSession) -> Iterator[None]:
    """Delta keeps every table that was opened in memory for an hour. The tables of a test are not needed after it."""
    yield
    spark._jvm.org.apache.spark.sql.delta.DeltaLog.clearCache()


@pytest.fixture
def make_copy(built_home: Path, tmp_path: Path, forget_tables: None) -> MakeContext:
    """Return a function that makes a context on a copy of all tables. The test may change the copy."""
    home = tmp_path / "copy"
    shutil.copytree(built_home, home, ignore=shutil.ignore_patterns(".*.crc"))
    # Spark remembers with full paths which message files it has read. A copy has other paths.
    for path in home.glob("dev/*/work/checkpoints/*/sources/*/*"):
        path.write_text(path.read_text(encoding="utf-8").replace(str(built_home), str(home)), encoding="utf-8")

    def make(**options: object) -> Context:
        return context_in(home, **options)

    return make


@pytest.fixture
def make_ctx(tmp_path: Path, forget_tables: None) -> MakeContext:
    """Return a function that makes a context. All contexts of one test share an empty storage of their own."""

    def make(**options: object) -> Context:
        return context_in(tmp_path / "home", **options)

    return make


@pytest.fixture
def ctx(make_ctx: MakeContext) -> Context:
    return make_ctx()


@pytest.fixture
def own_files(made_up_files: Path, tmp_path: Path) -> Path:
    """A copy of the made-up files that a test may change."""
    return Path(shutil.copytree(made_up_files, tmp_path / "files"))
