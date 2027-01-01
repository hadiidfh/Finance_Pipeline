"""close-run: the last step of every run, also after a failure (CMP-06, R5).

Airflow judges a run by its last step. So this step stores the final status, and then fails itself if a step failed.
"""

import os
from datetime import UTC, datetime

from pyspark.sql import functions as F

from crp.checks.kpis import record_kpis
from crp.checks.records import DQ_RESULT, RUN_LOG, add_records
from crp.common.context import Context, TaskResult
from crp.common.errors import PipelineError
from crp.common.log import log_event
from crp.tasks import LAST_TASK, expected_tasks

WHOLE_RUN = "whole run"


def run(ctx: Context) -> TaskResult:
    steps = _latest_status(ctx)
    expected = [name for name in expected_tasks(ctx.mode) if name != LAST_TASK]
    failed = [name for name in expected if steps.get(name) == "failed"]
    missing = [name for name in expected if name not in steps]
    if ctx.tables.exists(DQ_RESULT):
        record_kpis(ctx)
    problem = None
    if failed or missing:
        texts = [f"failed: {', '.join(failed)}"] if failed else []
        texts += [f"not run: {', '.join(missing)}"] if missing else []
        problem = "; ".join(texts)
    _record_whole_run(ctx, problem)
    if problem:
        raise PipelineError(f"The run is not complete ({problem}). The previous export stays in place")
    return TaskResult()


def _latest_status(ctx: Context) -> dict[str, str]:
    """Return the last status of every step of this run. A step that was repeated counts with its last result."""
    if not ctx.tables.exists(RUN_LOG):
        return {}
    rows = ctx.tables.read(RUN_LOG).where(F.col("run_id") == ctx.run_id)
    return dict(rows.groupBy("task").agg(F.max_by("status", "recorded_at")).collect())


def _record_whole_run(ctx: Context, problem: str | None) -> None:
    now, started = datetime.now(UTC), None
    if ctx.tables.exists(RUN_LOG):
        rows = ctx.tables.read(RUN_LOG).where(F.col("run_id") == ctx.run_id)
        # Seconds since 1970, because Python would read a Spark timestamp in the time zone of the machine.
        started = rows.agg(F.unix_timestamp(F.min("started_at"))).first()[0]
    started = datetime.fromtimestamp(started, UTC) if started is not None else now
    record = {
        "task": WHOLE_RUN,
        "status": "failed" if problem else "succeeded",
        "vintages": ",".join(map(str, ctx.vintages)),
        "mode": ctx.mode,
        "source": ctx.source,
        "started_at": started,
        "finished_at": now,
        "duration_seconds": round((now - started).total_seconds(), 1),
        "error": problem,
        "code_version": os.environ.get("CRP_VERSION", "not set"),
    }
    add_records(ctx, RUN_LOG, [record])
    log_event("run_finished", run_id=ctx.run_id, status=record["status"], error=problem)
