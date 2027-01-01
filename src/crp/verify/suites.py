"""verify: prove the pipeline from the outside (the ten checks of the skill verify-crp).

    python -m crp verify --suite fast --env dev     without containers, after every change
    python -m crp verify --suite full --env dev     the same with Kafka and SeaweedFS
    python -m crp verify --suite real --env prod    compares the stored tables with the raw files, changes nothing

The suites fast and full work on made-up data in storage areas of their own, which they remove at the end.
"""

import os
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from crp.common.errors import UsageError
from crp.common.masking import mask_error
from crp.verify import (
    check_api,
    check_balance,
    check_privacy,
    check_public,
    check_real,
    check_repeat,
    check_rows,
    check_rules,
    check_tests,
    check_trace,
)
from crp.verify.outcome import CheckResult, Part, Status, failed
from crp.verify.scenario import Scenario

PARALLEL_VARIABLE = "CRP_VERIFY_PARALLEL"
SOURCES = {"fast": "files", "full": "kafka"}
_SCENARIO_CHECKS: tuple[tuple[int, str, Callable[[Scenario], Iterable[Part]]], ...] = (
    (2, "PLANTED ERRORS", check_rows.check),
    (3, "BALANCE", check_balance.check),
    (4, "IDEMPOTENCY", check_repeat.check),
    (5, "BUSINESS RULES", check_rules.check),
    (6, "TRACE", check_trace.check),
    (7, "PUBLIC FILTER", check_public.check),
    (8, "SAVED API RESPONSE", check_api.check),
    (9, "PRIVACY", check_privacy.check),
)


def run_suite(suite: str, env: str) -> int:
    """Run one suite, print its results and return 1 if anything failed, else 0."""
    clock = time.monotonic()
    if suite == "real":
        if env != "prod":
            raise UsageError("The suite real compares the real data, so it needs --env prod")
        results = [_evaluate(10, "CONTROL TOTALS", check_real.check)]
        _print(results[0])
    else:
        if env == "prod":
            raise UsageError(f"The suite {suite} writes made-up data. Use it with --env dev or --env ci")
        with tempfile.TemporaryDirectory(prefix="crp-verify-", ignore_cleanup_errors=True) as folder:
            results = _made_up_data(suite, env, Path(folder))
    counts = Counter(result.status for result in results)
    numbers = ", ".join(f"{counts[status]} {status}" for status in Status)
    print(f"suite {suite}, env {env}: {numbers} in {time.monotonic() - clock:.0f} seconds", flush=True)
    return 1 if counts[Status.FAIL] else 0


def _made_up_data(suite: str, env: str, home: Path) -> list[CheckResult]:
    test = partial(_evaluate, 1, "TESTS", partial(check_tests.check, home / "tests", with_containers=suite == "full"))
    scenario = Scenario(env, SOURCES[suite], home)
    # Off by default: two Spark sessions at once need about 5 GB of memory.
    workers = 2 if os.environ.get(PARALLEL_VARIABLE) == "1" else 1
    try:
        _drive(scenario, scenario.prepare)
        with ThreadPoolExecutor(workers) as pool:
            tests = pool.submit(test)
            others = [
                pool.submit(_drive, scenario, part) for part in (scenario.drive_main_area, scenario.drive_other_areas)
            ]
            results = [tests.result()]
            _print(results[0])
            for other in others:
                other.result()
        for number, title, check in _SCENARIO_CHECKS:
            results.append(_evaluate(number, title, partial(check, scenario)))
            _print(results[-1])
        for command in scenario.all_commands():
            print(f"{command.seconds:>6.0f} s  {command.label}")
        return results
    finally:
        scenario.delete()


def _drive(scenario: Scenario, part: Callable[[], None]) -> None:
    if scenario.stopped:
        return
    try:
        part()
    except Exception as error:  # noqa: BLE001 - every check that needs the missing part reports this reason
        scenario.stopped = mask_error(error)


def _evaluate(number: int, title: str, check: Callable[[], Iterable[Part]]) -> CheckResult:
    """Run one check. If it crashes, the parts before the crash stay visible and the check has failed."""
    result = CheckResult(number, title)
    try:
        for part in check():
            result.parts.append(part)
    except Exception as error:  # noqa: BLE001 - a check that cannot run is a failed check
        result.parts.append(failed("the check could not be finished", mask_error(error)))
    return result


def _print(result: CheckResult) -> None:
    print("\n".join(result.lines()), flush=True)
