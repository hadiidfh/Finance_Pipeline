"""The Bronze loan tables: one row per source line, unchanged, with its origin (Technical Design §5.6, DR-08)."""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from crp.common.context import Context
from crp.common.layout import field_position

LOAN_TABLES = {
    "origination": "bronze.loan_origination_raw",
    "performance": "bronze.loan_performance_raw",
}
# NOT NULL: a message that cannot be read stops the whole commit, so a wrong line never enters the table.
COLUMNS = """
    record_key STRING NOT NULL, raw_line STRING NOT NULL, source_file STRING NOT NULL, line_no BIGINT NOT NULL,
    release STRING NOT NULL, vintage INT NOT NULL, run_id STRING NOT NULL, loaded_at TIMESTAMP NOT NULL"""


def read_loan_lines(ctx: Context, kind: str) -> DataFrame:
    """Return the lines of the selected vintages of the configured release."""
    return ctx.tables.read(LOAN_TABLES[kind], ctx.vintages).where(F.col("release") == ctx.settings.release)


def raw_field(kind: str, name: str) -> "F.Column":
    """Return one field of raw_line as text. Empty text becomes null."""
    fields = F.split("raw_line", r"\|", -1)
    return F.nullif(F.trim(F.get(fields, F.lit(field_position(kind, name)))), F.lit(""))
