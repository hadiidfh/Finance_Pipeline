"""The steps of a run: their order, how one step is run, and what is recorded about it."""

import fcntl
import importlib
import importlib.util
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic, sleep

from crp.checks.records import RUN_LOG, add_records
from crp.common.context import Context, TaskResult
from crp.common.errors import NotBuilt, PipelineError, ServiceUnavailable
from crp.common.interrupt import stop_after_ctrl_c
from crp.common.log import log_event
from crp.common.masking import mask_error


@dataclass(frozen=True)
class Task:
    """`module` has a function run(ctx). A missing module means that `built_by` is not done yet."""

    module: str
    built_by: str
    in_measures_only: bool = False


# The order follows the Technical Design §6.6.
TASKS = {
    "check-files": Task("crp.producer.check_files", "TSK-02"),
    "produce": Task("crp.producer.produce", "TSK-05"),
    "load-bronze": Task("crp.bronze.load_bronze", "TSK-06"),
    "fetch-bls": Task("crp.bronze.fetch_bls", "TSK-16"),
    "load-economic": Task("crp.bronze.load_economic", "TSK-16"),
    "build-silver": Task("crp.silver.build_silver", "TSK-07"),
    "check-silver": Task("crp.checks.check_silver", "TSK-08"),
    "build-dimensions": Task("crp.gold.build_dimensions", "TSK-09", in_measures_only=True),
    "build-facts": Task("crp.gold.build_facts", "TSK-09", in_measures_only=True),
    "build-measures": Task("crp.gold.build_measures", "TSK-10", in_measures_only=True),
    "check-gold": Task("crp.checks.check_gold", "TSK-08", in_measures_only=True),
    "build-public": Task("crp.export.build_public", "TSK-17", in_measures_only=True),
    "export": Task("crp.export.export", "TSK-12", in_measures_only=True),
    "close-run": Task("crp.checks.close_run", "TSK-08", in_measures_only=True),
}
LAST_TASK = "close-run"

# Texts of the connection errors of Java, Kafka, S3 and Python. Versions of curl write "could not" or "couldn't".
_CONNECTION_SIGNS = (
    "connection refused",
    "connectexception",
    "connection reset",
    "unknownhostexception",
    "could not resolve host",
    "couldn't resolve host",
    "could not connect to server",
    "couldn't connect to server",
    "unable to execute http request",
    "timed out waiting for a node assignment",
    "all broker connections are down",
    "broker transport failure",
    "_transport",
)


def expected_tasks(mode: str) -> list[str]:
    """Return the names of the steps of a run mode, in order."""
    return [name for name, task in TASKS.items() if mode == "full" or task.in_measures_only]


def is_built(name: str) -> bool:
    return importlib.util.find_spec(TASKS[name].module) is not None


def run_task(ctx: Context, name: str) -> None:
    """Run one step, retry connection errors, and record the result in ops.run_log."""
    stop_after_ctrl_c()
    task = TASKS[name]
    if not is_built(name):
        raise NotBuilt(f"{name} is not built yet, it belongs to {task.built_by}")
    facts = {"run_id": ctx.run_id, "task": name, "vintages": ",".join(map(str, ctx.vintages))}
    if name not in expected_tasks(ctx.mode):
        log_event("task_skipped", mode=ctx.mode, **facts)
        return
    log_event("task_started", mode=ctx.mode, source=ctx.source, **facts)
    started, clock = datetime.now(UTC), monotonic()
    result, error = TaskResult(), None
    try:
        result = _with_retries(ctx, name, importlib.import_module(task.module).run)
    except BaseException as failure:  # also Ctrl+C: an interrupted step has not succeeded
        error = failure
        raise
    finally:
        outcome = {
            "status": "failed" if error else "succeeded",
            "rows_in": result.rows_in,
            "rows_out": result.rows_out,
            "duration_seconds": round(monotonic() - clock, 1),
            "error": mask_error(error) if error else None,
        }
        log_event("task_finished", **facts, **outcome)
        _record(ctx, name, facts["vintages"], started, outcome, failed=error is not None)


def run_all(ctx: Context) -> None:
    """Run every step in order. The first failure stops the run; close-run follows in any case (R5)."""
    with _no_other_run(ctx):
        _run_steps(ctx)


@contextmanager
def _no_other_run(ctx: Context) -> Iterator[None]:
    """Refuse a second complete run in the same area. The lock ends with the process, also after a crash."""
    path = ctx.settings.folders.work / "run.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PipelineError(f"Another run is active in the area {path.parent}. Nothing was started") from None
        yield


def _run_steps(ctx: Context) -> None:
    names = expected_tasks(ctx.mode)
    not_built = [name for name in names if not is_built(name)]
    if not_built:
        log_event("tasks_not_built", run_id=ctx.run_id, tasks=", ".join(not_built))
    failure: Exception | None = None
    for name in names:
        if name == LAST_TASK or name in not_built:
            continue
        try:
            run_task(ctx, name)
        except Exception as error:  # noqa: BLE001 - close-run must follow every failure
            failure = error
            break
    if LAST_TASK not in not_built:
        try:
            run_task(ctx, LAST_TASK)
        except Exception as error:
            # The first failure explains the run better than the summary of close-run.
            raise (failure or error) from error
    if failure:
        raise failure


def _with_retries(ctx: Context, name: str, run: Callable[[Context], TaskResult]) -> TaskResult:
    """Repeat after a connection error only. Every step may run twice, because all writes are safe to repeat."""
    waits = ctx.settings.retry_waits_seconds
    for attempt, wait in enumerate((*waits, None), start=1):
        try:
            result = run(ctx)
            stop_after_ctrl_c()
            return result
        except Exception as error:
            stop_after_ctrl_c()
            if not is_connection_error(error):
                raise
            if wait is None:
                text = f"{name}: no connection after {attempt} attempts. {mask_error(error)}"
                raise ServiceUnavailable(text) from error
            log_event("connection_error", run_id=ctx.run_id, task=name, attempt=attempt, retry_in_seconds=wait)
            sleep(wait)
    raise AssertionError("the loop above always returns or raises")


def is_connection_error(error: BaseException) -> bool:
    if isinstance(error, ServiceUnavailable):
        return True
    if isinstance(error, PipelineError):
        return False
    text = f"{type(error).__name__} {error}".lower()
    return any(sign in text for sign in _CONNECTION_SIGNS)


def _record(
    ctx: Context, name: str, vintages: str, started: datetime, outcome: dict[str, object], failed: bool
) -> None:
    row = {
        "task": name,
        "vintages": vintages,
        "mode": ctx.mode,
        "source": ctx.source,
        "started_at": started,
        "finished_at": datetime.now(UTC),
        "code_version": os.environ.get("CRP_VERSION", "not set"),
        **outcome,
    }
    try:
        add_records(ctx, RUN_LOG, [row])
    except Exception as error:
        # After a failed step the first error matters more than a missing record, for example without storage.
        log_event("run_log_not_written", run_id=ctx.run_id, task=name, error=mask_error(error))
        if not failed:
            raise
