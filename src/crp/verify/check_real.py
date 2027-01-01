"""Check 10: on the server, the stored tables equal tools/control_totals.py on the raw files, number by number.

It prints only "match" or "no match", because a total of the real data can come from fewer than 10 loans.
"""

import tempfile
from collections.abc import Iterator
from pathlib import Path

from crp.common.settings import load_settings
from crp.common.storage import Storage, raw_loan_path
from crp.verify.outcome import Part, Status, failed
from crp.verify.stored_totals import read_totals
from crp.verify.totals import Totals, count_files, pairs


def check() -> Iterator[Part]:
    settings = load_settings("prod")
    storage = Storage(settings, "kafka")
    with tempfile.TemporaryDirectory(prefix="crp-verify-") as folder:
        counted: Totals = {}
        for vintage in settings.vintages:
            files = [raw_loan_path(settings, kind, vintage) for kind in ("origination", "performance")]
            with (
                storage.local_copy(files[0], Path(folder)) as origination,
                storage.local_copy(files[1], Path(folder)) as performance,
            ):
                counted[vintage] = count_files(origination, performance)
        stored = read_totals("prod", "kafka", {}, Path(folder) / "totals.json")
    found = list(pairs(counted, stored))
    if not found:
        yield failed("control totals", "there was nothing to compare")
    for name, left, right in found:
        yield Part(Status.PASS, f"{name}: match") if left == right else Part(Status.FAIL, f"{name}: no match")
