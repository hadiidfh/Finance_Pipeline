"""check-files: accept or reject the source files before anything is sent (CMP-01, FR-02, CTL-04)."""

from pathlib import PurePosixPath

from crp.checks.check import BLOCK, Check, finish_checks
from crp.common.context import Context, TaskResult
from crp.common.layout import KINDS, load_layout
from crp.common.storage import raw_loan_path, raw_mortgage_rate_path
from crp.producer.manifest import SentBefore, run_with_other_content, sent_before
from crp.producer.source_file import FileFacts, inspect, read_lines

MORTGAGE_RATE_HEADER = b"observation_date,MORTGAGE30US"


def run(ctx: Context) -> TaskResult:
    """Check the files of the selected vintages and the mortgage rate file."""
    results, lines, sent = [], 0, sent_before(ctx)
    for vintage in ctx.vintages:
        for kind in KINDS:
            result, facts = check_loan_file(ctx, kind, vintage, sent)
            results.append(result)
            lines += facts.lines if facts else 0
    results.append(_check_mortgage_rate_file(ctx))
    finish_checks(ctx, "raw", results)
    return TaskResult(rows_in=lines, rows_out=lines)


def check_loan_file(ctx: Context, kind: str, vintage: int, sent: SentBefore) -> tuple[Check, FileFacts | None]:
    """Return the result for one loan file, and its facts if the file exists."""
    path = raw_loan_path(ctx.settings, kind, vintage)
    name = PurePosixPath(path).name

    def result(check: str, rule: str, detail: str, passed: bool = False, **numbers: int) -> Check:
        return Check(check, rule, BLOCK, passed, f"{name}: {detail}", "raw", vintage, **numbers)

    if not ctx.storage.exists(path):
        return result("file_present", "IR-01", f"the file is missing in the raw area ({path})"), None
    fields = len(load_layout()[kind])
    with ctx.storage.open(path) as file:
        facts = inspect(file, fields)
    if facts.lines == 0:
        return result("dq_field_count", "CTL-04, FR-02", "the file is empty", failed=0, checked=0), facts
    if facts.bad_lines:
        detail = (
            f"{facts.bad_lines} of {facts.lines} lines are not text with {fields} fields, the first is line "
            f"{facts.first_bad_line}. The whole file is rejected and nothing is sent"
        )
        return (
            result("dq_field_count", "CTL-04, FR-02", detail, failed=facts.bad_lines, checked=facts.lines),
            facts,
        )
    if earlier := run_with_other_content(sent, name, facts.checksum):
        detail = (
            f"run {earlier} sent a file with this name but other content. Use the file of that run, or load "
            "all files into an empty storage area (docs/runbook.md)"
        )
        return result("file_unchanged", "R4", detail), facts
    detail = f"{facts.lines} lines with {fields} fields"
    return (
        result("dq_field_count", "CTL-04, FR-02", detail, passed=True, failed=0, checked=facts.lines),
        facts,
    )


def _check_mortgage_rate_file(ctx: Context) -> Check:
    path = raw_mortgage_rate_path(ctx.settings)
    name = PurePosixPath(path).name
    if not ctx.storage.exists(path):
        detail = f"{name}: the file is missing in the raw area ({path})"
        return Check("file_present", "IR-03", BLOCK, passed=False, detail=detail, table_name="raw")
    with ctx.storage.open(path) as file:
        lines = [line.rstrip(b"\r\n") for line in read_lines(file)]
    passed = len(lines) > 1 and lines[0] == MORTGAGE_RATE_HEADER
    wanted = MORTGAGE_RATE_HEADER.decode()
    detail = f"{name}: {max(len(lines) - 1, 0)} weeks" if passed else f"{name}: no weeks below the header {wanted}"
    return Check("mortgage_rate_header", "IR-03", BLOCK, passed, detail, "raw", checked=len(lines))
