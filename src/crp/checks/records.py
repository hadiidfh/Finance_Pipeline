"""The run records in the ops tables (Technical Design §6.9 to §6.11, R3). Rows are added, never changed."""

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime

from pyspark.sql.types import StructType

from crp.common.context import Context

RUN_LOG = "ops.run_log"
SOURCE_MANIFEST = "ops.source_manifest"
RUN_INPUT = "ops.run_input"
DQ_RESULT = "ops.dq_result"
RECONCILIATION = "ops.reconciliation_result"

_COLUMNS = {
    RUN_LOG: """
        run_id string, task string, status string, vintages string, mode string, source string,
        rows_in bigint, rows_out bigint, started_at timestamp, finished_at timestamp, duration_seconds double,
        error string, code_version string, recorded_at timestamp""",
    # Status "sending" is written before the first message, "sent" after the broker confirmed all messages of a month.
    # Economic files are read directly, without messages: "loaded".
    SOURCE_MANIFEST: """
        run_id string, source_file string, report_month date, status string, file_type string, vintage int,
        release string, checksum string, lines bigint, messages_sent bigint, retrieved_at timestamp,
        recorded_at timestamp""",
    RUN_INPUT: """
        run_id string, vintage int, source_file string, file_type string, checksum string,
        loaded_by_run_id string, rows bigint, recorded_at timestamp""",
    DQ_RESULT: """
        run_id string, layer string, kind string, name string, rule string, table_name string, vintage int,
        severity string, passed boolean, failed bigint, checked bigint, detail string, recorded_at timestamp""",
    RECONCILIATION: """
        run_id string, control string, name string, vintage int, item string, left_name string,
        left_value decimal(20,2), right_name string, right_value decimal(20,2), difference decimal(20,2),
        tolerance decimal(20,2), passed boolean, recorded_at timestamp""",
}


def add_records(ctx: Context, table: str, rows: Iterable[Mapping[str, object]]) -> None:
    """Add rows of this run to one ops table."""
    now = datetime.now(UTC)
    complete = [{"run_id": ctx.run_id, "recorded_at": now, **row} for row in rows]
    ctx.tables.append(table, complete, StructType.fromDDL(_COLUMNS[table]))
