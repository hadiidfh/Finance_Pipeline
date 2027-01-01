"""Check 8: the BLS client asks once, saves the answer and reuses it. The real API is never called."""

from collections.abc import Iterator

from crp.verify.outcome import Part, compared, expect, not_built
from crp.verify.scenario import Scenario

# 51 series, at most 50 in one request.
REQUESTS_OF_ONE_CALL = 2


def check(scenario: Scenario) -> Iterator[Part]:
    if not scenario.can_run("fetch-bls"):
        yield not_built("one call, then reuse", ["fetch-bls"])
        return
    scenario.need("first")
    first = scenario.bls_requests["first"]
    yield expect(
        f"the first run without a saved answer sends {REQUESTS_OF_ONE_CALL} requests",
        first == REQUESTS_OF_ONE_CALL,
        f"{first} requests",
    )
    scenario.need("second")
    later = scenario.bls_requests["second"] - first
    yield expect("the second run sends none", later == 0, f"{later} requests")
    if scenario.can_run("load-economic"):
        rows = scenario.table("second", "bronze.bls_unemployment_raw")
        leaks = [f"row {number}" for number, row in enumerate(rows, start=1) if scenario.key in str(row)]
        yield compared("stored BLS values without the key", len(rows), leaks)
    else:
        yield not_built("stored BLS values", ["load-economic"])
