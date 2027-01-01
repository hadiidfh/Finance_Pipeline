"""load-economic: store the saved BLS responses and the FRED file unchanged in Bronze (CMP-03, IR-02, IR-03)."""

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import PurePosixPath

from pyspark.sql.types import StructType

from crp.bronze.bls_responses import SavedResponse, complete_responses
from crp.checks.records import SOURCE_MANIFEST, add_records
from crp.common.context import Context, TaskResult
from crp.common.errors import PipelineError
from crp.common.storage import raw_mortgage_rate_path
from crp.producer.check_files import MORTGAGE_RATE_HEADER
from crp.producer.source_file import read_lines

BLS_TABLE = "bronze.bls_unemployment_raw"
FRED_TABLE = "bronze.fred_mortgage_raw"
_BLS_COLUMNS = """
    series_id string, year string, period string, value string, footnotes string, retrieved_at timestamp,
    source_file string, run_id string, loaded_at timestamp"""
_FRED_COLUMNS = "source_file string, line_no bigint, raw_line string, run_id string, loaded_at timestamp"


def run(ctx: Context) -> TaskResult:
    """Replace both Bronze tables, then record every file with its checksum."""
    responses = complete_responses(ctx)
    if not responses:
        raise PipelineError("There is no complete saved BLS response in the raw area. Run fetch-bls first")
    mortgage_file, mortgage_lines = _read_mortgage_rate_file(ctx)
    loaded_at = datetime.now(UTC)

    bls_rows = [row for response in responses for row in _bls_rows(ctx, response, loaded_at)]
    fred_rows = [(mortgage_file["source_file"], number, line, ctx.run_id, loaded_at) for number, line in mortgage_lines]
    _replace(ctx, BLS_TABLE, _BLS_COLUMNS, bls_rows)
    _replace(ctx, FRED_TABLE, _FRED_COLUMNS, fred_rows)

    loaded = [*(file for response in responses for file in _bls_files(response)), mortgage_file]
    add_records(ctx, SOURCE_MANIFEST, [file | {"status": "loaded"} for file in loaded])
    rows = len(bls_rows) + len(fred_rows)
    return TaskResult(rows_in=sum(file["lines"] for file in loaded), rows_out=rows)


def _replace(ctx: Context, table: str, columns: str, rows: list[tuple]) -> None:
    ctx.tables.replace(table, ctx.spark.createDataFrame(rows, StructType.fromDDL(columns)).coalesce(1))


def _bls_rows(ctx: Context, response: SavedResponse, loaded_at: datetime) -> Iterator[tuple]:
    """Give one row per series and month, with every text as received."""
    for part in response.parts:
        for series in part.series:
            for entry in series["data"]:
                yield (
                    series["seriesID"],
                    *(_text(entry.get(name)) for name in ("year", "period", "value")),
                    json.dumps(entry.get("footnotes"), ensure_ascii=False),
                    response.retrieved_at,
                    part.source_file,
                    ctx.run_id,
                    loaded_at,
                )


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _bls_files(response: SavedResponse) -> list[dict[str, object]]:
    return [
        {
            "source_file": part.source_file,
            "file_type": "unemployment",
            "checksum": part.checksum,
            "lines": part.values,
            "retrieved_at": response.retrieved_at,
        }
        for part in response.parts
    ]


def _read_mortgage_rate_file(ctx: Context) -> tuple[dict[str, object], list[tuple[int, str]]]:
    """Return the facts of the file, and its lines below the header with their line numbers."""
    path = raw_mortgage_rate_path(ctx.settings)
    name = PurePosixPath(path).name
    if not ctx.storage.exists(path):
        raise PipelineError(f"{name} is missing in the raw area ({path}). Copy it with add-raw")
    with ctx.storage.open(path) as file:
        lines = list(read_lines(file))
    if not lines or lines[0].rstrip(b"\r\n") != MORTGAGE_RATE_HEADER:
        raise PipelineError(f"{name}: line 1 is not the header {MORTGAGE_RATE_HEADER.decode()}. Download it again")
    # A byte that is no text becomes a mark. The checks of Silver find it, because the line has no valid value then.
    texts = [line.rstrip(b"\r\n").decode("utf-8", errors="replace") for line in lines]
    facts = {
        "source_file": name,
        "file_type": "mortgage_rate",
        "checksum": hashlib.sha256(b"".join(lines)).hexdigest(),
        "lines": len(lines) - 1,
    }
    return facts, list(enumerate(texts, start=1))[1:]
