"""What one run knows: its settings, its identifier and the connections, opened when first used."""

import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property

from pyspark.sql import SparkSession

from crp.common.errors import UsageError
from crp.common.settings import Settings
from crp.common.spark import build_session
from crp.common.storage import Storage
from crp.common.tables import Tables

SOURCES = ("kafka", "files")
MODES = ("full", "measures-only")
# Airflow uses run identifiers such as manual__2026-12-31T00:00:00+00:00.
_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:+-]{2,99}")


@dataclass(frozen=True)
class TaskResult:
    """What a step reports for the run log."""

    rows_in: int | None = None
    rows_out: int | None = None


@dataclass
class Context:
    settings: Settings
    run_id: str
    vintages: tuple[int, ...]
    source: str = "kafka"
    mode: str = "full"
    refresh_bls: bool = False

    def __post_init__(self) -> None:
        if not _RUN_ID.fullmatch(self.run_id):
            raise UsageError("A run identifier has 3 to 100 letters, digits or the characters _ . : + -")
        unknown = sorted(set(self.vintages) - set(self.settings.vintages))
        if unknown or not self.vintages:
            raise UsageError(f"Unknown vintages {unknown}. The settings name {list(self.settings.vintages)}")
        if self.source == "files" and not self.settings.allow_source_files:
            raise UsageError(
                f"--source files is not allowed in {self.settings.environment}: real data goes through Kafka"
            )

    @cached_property
    def storage(self) -> Storage:
        return Storage(self.settings, self.source)

    @cached_property
    def spark(self) -> SparkSession:
        return build_session(self.settings, use_s3=self.storage.is_s3)

    @cached_property
    def tables(self) -> Tables:
        self.storage.make_bucket()
        return Tables(self.spark, self.storage)


def new_run_id() -> str:
    """Return an identifier that sorts by time."""
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(2)}"
