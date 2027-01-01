"""The order of the steps, the retries and the run log (R5, NFR-04)."""

import subprocess
import sys
import types
from collections.abc import Callable
from importlib.machinery import ModuleSpec
from pathlib import Path

import pytest
from py4j.protocol import Py4JError

import crp.tasks
from crp.checks.records import RUN_LOG
from crp.common.context import Context, TaskResult
from crp.common.errors import CheckFailed, NotBuilt, PipelineError, ServiceUnavailable, UsageError
from crp.tasks import TASKS, Task, expected_tasks, run_all, run_task

Step = Callable[[Context], TaskResult]


@pytest.fixture
def replace_steps(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    """Put simple functions in the place of the real steps. Returns the list of the steps that ran."""
    ran: list[str] = []

    def replace(**steps: Step) -> list[str]:
        tasks = {}
        for python_name, step in steps.items():
            name = python_name.replace("_", "-")
            module = types.ModuleType(f"made_up_step_{python_name}")
            module.__spec__ = ModuleSpec(module.__name__, None)

            def run(ctx: Context, name: str = name, step: Step = step) -> TaskResult:
                ran.append(name)
                return step(ctx)

            module.run = run
            monkeypatch.setitem(sys.modules, module.__name__, module)
            tasks[name] = Task(module.__name__, "TSK-00", in_measures_only=name in ("build-facts", "close-run"))
        monkeypatch.setattr(crp.tasks, "TASKS", tasks)
        return ran

    return replace


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    slept: list[int] = []
    monkeypatch.setattr("crp.tasks.sleep", slept.append)
    return slept


def good(_: Context) -> TaskResult:
    return TaskResult(rows_in=5, rows_out=4)


def failing(error: BaseException) -> Step:
    def step(_: Context) -> TaskResult:
        raise error

    return step


def run_log(ctx: Context) -> list[tuple]:
    rows = ctx.tables.read(RUN_LOG).orderBy("recorded_at").collect()
    return [(row["task"], row["status"], row["rows_in"], row["rows_out"]) for row in rows]


def test_the_order_follows_the_design() -> None:
    names = [name.replace("-", "_") for name in TASKS]
    assert names == [
        *("check_files", "produce", "load_bronze", "fetch_bls", "load_economic", "build_silver", "check_silver"),
        *("build_dimensions", "build_facts", "build_measures", "check_gold", "build_public", "export", "close_run"),
    ]
    assert expected_tasks("measures-only")[0] == "build-dimensions"
    assert expected_tasks("measures-only")[-1] == "close-run"


def test_every_step_is_logged(ctx: Context, replace_steps: Callable[..., list[str]]) -> None:
    ran = replace_steps(produce=good, build_facts=good, close_run=good)
    run_all(ctx)
    assert ran == ["produce", "build-facts", "close-run"]
    assert run_log(ctx) == [(name, "succeeded", 5, 4) for name in ran]


def test_a_failure_stops_the_run_and_close_run_follows(ctx: Context, replace_steps: Callable[..., list[str]]) -> None:
    ran = replace_steps(
        check_files=good,
        produce=failing(CheckFailed("the file has 34 fields")),
        build_facts=good,
        close_run=failing(PipelineError("the run failed")),
    )
    with pytest.raises(CheckFailed, match="34 fields"):
        run_all(ctx)
    assert ran == ["check-files", "produce", "close-run"]
    assert [row[:2] for row in run_log(ctx)] == [
        ("check-files", "succeeded"),
        ("produce", "failed"),
        ("close-run", "failed"),
    ]


def test_two_runs_at_the_same_time_are_refused(
    ctx: Context, make_ctx: Callable[..., Context], replace_steps: Callable[..., list[str]]
) -> None:
    def start_another_run(_: Context) -> TaskResult:
        with pytest.raises(PipelineError, match="Another run is active in the area"):
            run_all(make_ctx(run_id="second"))
        return TaskResult()

    ran = replace_steps(produce=start_another_run, close_run=good)
    run_all(ctx)
    assert ran == ["produce", "close-run"]
    run_all(make_ctx(run_id="later"))
    assert ran == ["produce", "close-run"] * 2


def test_a_run_fails_when_only_close_run_fails(ctx: Context, replace_steps: Callable[..., list[str]]) -> None:
    replace_steps(produce=good, close_run=failing(PipelineError("a step is missing in the run log")))
    with pytest.raises(PipelineError, match="a step is missing"):
        run_all(ctx)


def test_a_connection_error_is_repeated_with_growing_waits(
    ctx: Context, replace_steps: Callable[..., list[str]], waits: list[int]
) -> None:
    answers = [ConnectionError("Connection refused"), ServiceUnavailable("Kafka does not answer"), None]

    def step(_: Context) -> TaskResult:
        if error := answers.pop(0):
            raise error
        return TaskResult(rows_out=1)

    ran = replace_steps(produce=step)
    run_task(ctx, "produce")
    assert (ran, waits) == (["produce"] * 3, [2, 5])
    assert run_log(ctx) == [("produce", "succeeded", None, 1)]


def test_without_a_connection_the_run_ends_with_code_75(
    ctx: Context, replace_steps: Callable[..., list[str]], waits: list[int]
) -> None:
    ran = replace_steps(produce=failing(ConnectionError("Connection refused")))
    with pytest.raises(ServiceUnavailable, match="no connection after 4 attempts") as caught:
        run_task(ctx, "produce")
    assert (len(ran), waits, caught.value.exit_code) == (4, [2, 5, 10], 75)


@pytest.mark.parametrize("error", [CheckFailed("rows differ"), UsageError("wrong"), ValueError("a bug")])
def test_other_errors_are_never_repeated(
    ctx: Context, replace_steps: Callable[..., list[str]], waits: list[int], error: Exception
) -> None:
    ran = replace_steps(produce=failing(error))
    with pytest.raises(type(error)):
        run_task(ctx, "produce")
    assert (ran, waits) == (["produce"], [])


def test_an_interrupted_step_is_not_a_success(ctx: Context, replace_steps: Callable[..., list[str]]) -> None:
    """Ctrl+C stops at once, without close-run. The run log must not say that the step succeeded."""
    ran = replace_steps(produce=failing(KeyboardInterrupt()), build_facts=good, close_run=good)
    with pytest.raises(KeyboardInterrupt):
        run_all(ctx)
    assert ran == ["produce"]
    assert run_log(ctx) == [("produce", "failed", None, None)]


@pytest.mark.parametrize("error", [Py4JError("An error occurred while calling o63.load"), None])
def test_ctrl_c_that_was_caught_in_a_step_still_stops_the_run(
    ctx: Context, replace_steps: Callable[..., list[str]], press_ctrl_c: Callable[[], None], error: Exception | None
) -> None:
    """The library between Python and Spark catches it. What arrives is its own error, or nothing at all."""

    def step(_: Context) -> TaskResult:
        press_ctrl_c()
        if error:
            raise error
        return TaskResult()

    ran = replace_steps(build_silver=step, build_facts=good, close_run=good)
    with pytest.raises(KeyboardInterrupt):
        run_all(ctx)
    assert ran == ["build-silver"]
    assert run_log(ctx) == [("build-silver", "failed", None, None)]


def test_ctrl_c_that_was_caught_between_two_steps_still_stops_the_run(
    ctx: Context,
    replace_steps: Callable[..., list[str]],
    press_ctrl_c: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def add_records(*_: object) -> None:
        press_ctrl_c()
        raise Py4JError("An error occurred while calling o63.load")

    monkeypatch.setattr("crp.tasks.add_records", add_records)
    ran = replace_steps(build_silver=good, build_facts=good, close_run=good)
    with pytest.raises(KeyboardInterrupt):
        run_all(ctx)
    assert ran == ["build-silver"]


_FIRST_USE_OF_SPARK = """
import sys
from importlib import import_module
from crp.common.context import Context
from crp.common.settings import load_settings
from crp.tasks import TASKS

class SparkStarts(Exception): pass

def start(self): raise SparkStarts

Context.spark = Context.tables = property(start)
names = list(TASKS)
for name in names[names.index("build-silver"):]:
    try:
        import_module(TASKS[name].module).run(Context(load_settings("dev"), "alone", (2007,), source="files"))
        print(name, "nothing")
    except Exception as error:
        print(name, type(error).__name__)
"""


def test_every_step_can_be_the_first_one_that_uses_spark(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Airflow starts every step in a process of its own. Spark columns cannot be written before Spark runs."""
    monkeypatch.setenv("CRP_HOME", str(tmp_path))
    answer = subprocess.run(
        [sys.executable, "-c", _FIRST_USE_OF_SPARK], capture_output=True, text=True, check=True, timeout=60
    )
    names = list(TASKS)
    assert answer.stdout.splitlines() == [f"{name} SparkStarts" for name in names[names.index("build-silver") :]]


def test_the_run_log_holds_no_private_content(ctx: Context, replace_steps: Callable[..., list[str]]) -> None:
    replace_steps(produce=failing(ValueError("cannot read F07Q19900001|200702|1|0|3|357||||")))
    with pytest.raises(ValueError, match="cannot read"):
        run_task(ctx, "produce")
    assert ctx.tables.read(RUN_LOG).first()["error"] == "ValueError: <source line>"


def test_a_missing_step_is_not_built(ctx: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(crp.tasks.TASKS, "produce", Task("crp.producer.not_there", "TSK-05"))
    with pytest.raises(NotBuilt, match="produce is not built yet, it belongs to TSK-05"):
        run_task(ctx, "produce")


def test_measures_only_leaves_out_the_steps_before_gold(
    make_ctx: Callable[..., Context], replace_steps: Callable[..., list[str]]
) -> None:
    ran = replace_steps(produce=good, build_facts=good, close_run=good)
    ctx = make_ctx(mode="measures-only")
    run_all(ctx)
    run_task(ctx, "produce")
    assert ran == ["build-facts", "close-run"]
