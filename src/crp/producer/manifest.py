"""What was sent before: the file manifest answers whether a file has changed since (R4)."""

from collections.abc import Mapping

from pyspark.sql import functions as F

from crp.checks.records import SOURCE_MANIFEST
from crp.common.context import Context

# File name -> checksum -> the first run that sent this content.
SentBefore = Mapping[str, Mapping[str, str]]


def sent_before(ctx: Context) -> SentBefore:
    """Return the contents that were sent for each file name of this release.

    Rows of status "sending" count too: after an interrupted run some lines of the file may be stored already.
    """
    if not ctx.tables.exists(SOURCE_MANIFEST):
        return {}
    contents = (
        ctx.tables.read(SOURCE_MANIFEST)
        .where((F.col("release") == ctx.settings.release) & F.col("status").isin("sending", "sent"))
        .groupBy("source_file", "checksum")
        .agg(F.min_by("run_id", "recorded_at").alias("run_id"))
    )
    found: dict[str, dict[str, str]] = {}
    for row in contents.collect():
        found.setdefault(row["source_file"], {})[row["checksum"]] = row["run_id"]
    return found


def run_with_other_content(sent: SentBefore, source_file: str, checksum: str) -> str | None:
    """Return a run that sent a file with this name but another content.

    Bronze only adds new lines, so the changed lines of such a file would be ignored without a message.
    """
    return next((run for known, run in sorted(sent.get(source_file, {}).items()) if known != checksum), None)
