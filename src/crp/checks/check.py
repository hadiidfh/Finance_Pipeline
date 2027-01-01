"""The result of one data quality check, and what happens when a blocking check fails."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from pyspark.sql import functions as F

from crp.checks.records import DQ_RESULT, add_records
from crp.common.context import Context
from crp.common.errors import CheckFailed, ServiceUnavailable
from crp.common.log import log_event
from crp.common.masking import mask_error

BLOCK, WARN, INFO = "block", "warn", "info"
_COULD_RUN = "CMP-06"


@dataclass(frozen=True)
class Check:
    """`detail` says what is wrong and where, with counts and names only."""

    name: str
    rule: str
    severity: str
    passed: bool
    detail: str
    table_name: str | None = None
    vintage: int | None = None
    failed: int | None = None
    checked: int | None = None
    kind: str = "check"


def run_checks(ctx: Context, layer: str, checks: Iterable[Callable[[Context], list[Check]]]) -> None:
    """Run all checks of a layer, store every result, then stop the run if a blocking check failed.

    All checks run before the run stops, so one run shows every problem. A check that cannot run counts as failed.
    """
    results: list[Check] = []
    could_run = set()
    for check in checks:
        try:
            results += check(ctx)
            could_run.add(check.__name__)
        except ServiceUnavailable:
            raise
        except Exception as error:  # noqa: BLE001 - whatever went wrong, the check has not passed
            detail = f"The check could not run. {mask_error(error)}"
            results.append(Check(check.__name__, _COULD_RUN, BLOCK, passed=False, detail=detail))
    for name in sorted(could_run & _could_not_run_before(ctx, layer, {result.vintage for result in results})):
        results.append(Check(name, _COULD_RUN, BLOCK, passed=True, detail="The check could run in the repeated step"))
    finish_checks(ctx, layer, results)


def _could_not_run_before(ctx: Context, layer: str, vintages: set[int | None]) -> set[str]:
    """Return the checks that could not run in an earlier attempt of this step, if this one has all its vintages.

    Such a failure has the name of the function, because its results were not known. They have other names, so without
    a new record for the function the failure would stay the latest one.
    """
    if not ctx.tables.exists(DQ_RESULT):
        return set()
    of_this_step = (F.col("run_id") == ctx.run_id) & (F.col("layer") == layer) & (F.col("kind") == "check")
    earlier = ctx.tables.read(DQ_RESULT).where(of_this_step).select("name", "rule", "vintage", "passed").collect()
    if {row["vintage"] for row in earlier} - vintages - {None}:
        return set()
    return {row["name"] for row in earlier if row["rule"] == _COULD_RUN and not row["passed"]}


def finish_checks(ctx: Context, layer: str, results: list[Check]) -> None:
    """Store the results and raise CheckFailed if a blocking check failed."""
    add_records(ctx, DQ_RESULT, [vars(result) | {"layer": layer} for result in results])
    for result in results:
        if not result.passed and result.severity != INFO:
            log_event("check_failed", run_id=ctx.run_id, layer=layer, **_facts(result))
    blocking = [result for result in results if result.severity == BLOCK and not result.passed]
    if blocking:
        texts = "; ".join(f"{result.name}: {result.detail}" for result in blocking[:3])
        more = f" (and {len(blocking) - 3} more, see ops.dq_result)" if len(blocking) > 3 else ""
        raise CheckFailed(f"{len(blocking)} blocking checks of layer {layer} failed. {texts}{more}")


def _facts(result: Check) -> dict[str, object]:
    names = ("name", "rule", "severity", "table_name", "vintage", "failed", "checked", "detail")
    return {name: getattr(result, name) for name in names}
