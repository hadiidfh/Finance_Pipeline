"""produce: send the lines of the loan files, one message per line, oldest reporting month first (CMP-01, TR-02)."""

import mmap
from array import array
from collections.abc import Iterator
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

from crp.checks.check import finish_checks
from crp.checks.records import SOURCE_MANIFEST, add_records
from crp.common.context import Context, TaskResult
from crp.common.errors import PipelineError
from crp.common.layout import KINDS, field_position
from crp.common.message import FileHeader
from crp.common.storage import raw_loan_path
from crp.producer.channels import open_channel
from crp.producer.check_files import check_loan_file
from crp.producer.manifest import SentBefore, sent_before
from crp.producer.source_file import SEPARATOR

# Line numbers and positions of the lines of one month. Eight bytes per value, so millions of lines fit in memory.
MonthLines = dict[date | None, tuple[array, array]]


def run(ctx: Context) -> TaskResult:
    """Send the origination file and then the performance file of every vintage."""
    before = sent_before(ctx)
    months = [month for vintage in ctx.vintages for kind in KINDS for month in _send_file(ctx, kind, vintage, before)]
    add_records(ctx, SOURCE_MANIFEST, months)
    return TaskResult(
        rows_in=sum(month["lines"] for month in months), rows_out=sum(month["messages_sent"] for month in months)
    )


def _send_file(ctx: Context, kind: str, vintage: int, before: SentBefore) -> list[dict[str, Any]]:
    """Send one file and return a manifest row for each reporting month."""
    # The check is repeated here: the file could have changed, and this step can also be started on its own.
    check, facts = check_loan_file(ctx, kind, vintage, before)
    if not check.passed or facts is None:
        finish_checks(ctx, "raw", [check])
        raise AssertionError("finish_checks stops the run when the file is rejected")
    path = raw_loan_path(ctx.settings, kind, vintage)
    name = PurePosixPath(path).name
    common = {
        "source_file": name,
        "file_type": kind,
        "vintage": vintage,
        "release": ctx.settings.release,
        "checksum": facts.checksum,
    }
    # Written before the first message, so a changed file is noticed even after an interrupted run (R4).
    add_records(ctx, SOURCE_MANIFEST, [{**common, "status": "sending", "lines": facts.lines}])
    header = FileHeader(kind, name, ctx.settings.release, vintage, ctx.run_id)
    rows = []
    with ctx.storage.local_copy(path, ctx.settings.folders.work) as file, open_channel(ctx, kind, vintage) as channel:
        for month, numbered_lines in _by_month(file, kind):
            count = 0
            for line_no, line in numbered_lines:
                channel.send(header.key(line_no), header.message(line_no, line))
                count += 1
            sent = channel.confirm()
            if sent != count:
                raise PipelineError(f"{name}: {count} lines of month {month} but {sent} confirmed messages")
            rows.append({**common, "status": "sent", "report_month": month, "lines": count, "messages_sent": sent})
    total = sum(row["messages_sent"] for row in rows)
    if total != facts.lines:
        raise PipelineError(f"{name}: {facts.lines} lines but {total} messages. The file changed while it was sent")
    return rows


def _by_month(file: Path, kind: str) -> Iterator[tuple[date | None, Iterator[tuple[int, str]]]]:
    """Give the lines of each reporting month, oldest month first. An origination file has no month."""
    with file.open("rb") as content, mmap.mmap(content.fileno(), 0, access=mmap.ACCESS_READ) as text:
        months = _find_lines(text, kind)
        # Lines without a readable month come last. They must arrive too, because Silver puts them in quarantine.
        for month in sorted(months, key=lambda value: value or date.max):
            yield month, _read_lines(text, *months[month])


def _find_lines(text: mmap.mmap, kind: str) -> MonthLines:
    month_field = field_position(kind, "report_month") if kind == "performance" else None
    months: MonthLines = {}
    position = line_no = 0
    while line := text.readline():
        line_no += 1
        month = None if month_field is None else _month(line.split(SEPARATOR, month_field + 1)[month_field])
        numbers, positions = months.setdefault(month, (array("q"), array("q")))
        numbers.append(line_no)
        positions.append(position)
        position += len(line)
    return months


def _read_lines(text: mmap.mmap, numbers: array, positions: array) -> Iterator[tuple[int, str]]:
    for line_no, position in zip(numbers, positions, strict=True):
        text.seek(position)
        yield line_no, text.readline().rstrip(b"\r\n").decode("utf-8")


def _month(value: bytes) -> date | None:
    digits = value.strip()
    if len(digits) != 6 or not digits.isdigit() or not 1 <= int(digits[4:]) <= 12 or digits[:4] == b"0000":
        return None
    return date(int(digits[:4]), int(digits[4:]), 1)
