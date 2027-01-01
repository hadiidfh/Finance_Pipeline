"""Read small Delta tables at an earlier version without Spark, from their log and their Parquet files.

A start of Spark costs more time than all these reads together. It is also a second opinion: a table that only the
pipeline's own settings can read would be found here. Too simple for the real tables, because every row becomes a dict.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from urllib.parse import unquote

import pyarrow as pa
import pyarrow.parquet as pq

from crp.common.errors import PipelineError
from crp.common.storage import Storage

LAYERS = ("bronze", "silver", "gold", "ops")
_COMMIT = re.compile(r"(?P<table>[^/]+/[^/]+)/_delta_log/(?P<version>\d{20})\.json")
# The values of partition columns are text in the log.
_PARTITION_TYPES: dict[str, Callable[[str], object]] = {"integer": int, "string": str, "date": date.fromisoformat}


def table_versions(storage: Storage) -> dict[str, int]:
    """Return the last commit of every table, found from the names of the log files."""
    versions: dict[str, int] = {}
    for layer in LAYERS:
        for path in storage.list_files(layer):
            if match := _COMMIT.fullmatch(path):
                table = match["table"].replace("/", ".")
                versions[table] = max(versions.get(table, -1), int(match["version"]))
    return versions


def read_rows(storage: Storage, table: str, version: int) -> list[dict[str, object]]:
    """Return all rows of a table as they were after the given commit."""
    folder = table.replace(".", "/")
    files: dict[str, dict[str, str | None]] = {}
    schema: list[dict] = []
    for number in range(version + 1):
        for action in _actions(storage, folder, number):
            if "metaData" in action:
                schema = json.loads(action["metaData"]["schemaString"])["fields"]
            elif "add" in action:
                if action["add"].get("deletionVector"):
                    raise PipelineError(f"{table} uses deletion vectors, which this reader does not know")
                files[action["add"]["path"]] = action["add"]["partitionValues"]
            elif "remove" in action:
                files.pop(action["remove"]["path"], None)
    types = {field["name"]: field["type"] for field in schema}
    rows = []
    for path, partition in files.items():
        with storage.open(f"{folder}/{unquote(path)}") as file:
            content = pa.BufferReader(file.read())
        fixed = {name: _partition_value(text, types[name]) for name, text in partition.items()}
        for row in pq.read_table(content, coerce_int96_timestamp_unit="us").to_pylist():
            # A file that was written before a column existed has no value for it.
            rows.append({name: fixed.get(name, row.get(name)) for name in types})
    return rows


def commit_times(storage: Storage, table: str, version: int) -> list[datetime]:
    """Return when each commit of a table was made."""
    times = [
        action["commitInfo"]["timestamp"]
        for number in range(version + 1)
        for action in _actions(storage, table.replace(".", "/"), number)
        if "commitInfo" in action
    ]
    return [datetime.fromtimestamp(milliseconds / 1000, UTC) for milliseconds in times]


def _actions(storage: Storage, folder: str, number: int) -> list[dict]:
    with storage.open(f"{folder}/_delta_log/{number:020}.json") as file:
        return [json.loads(line) for line in file.read().decode().splitlines()]


def _partition_value(text: str | None, kind: str) -> object:
    return None if text is None else _PARTITION_TYPES[kind](text)
