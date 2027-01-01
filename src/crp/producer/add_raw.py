"""add-raw: copy the downloaded files unchanged into the raw area. Safe to repeat."""

import hashlib
import io
from pathlib import Path
from typing import BinaryIO

from crp.common.context import Context
from crp.common.errors import PipelineError, UsageError
from crp.common.layout import KINDS
from crp.common.log import log_event
from crp.common.storage import RAW_UNEMPLOYMENT_FOLDER, raw_loan_path, raw_mortgage_rate_path


def add_raw(ctx: Context, folder: Path) -> int:
    """Copy the files of the selected vintages and the economic files. Return the number of new files.

    A file that is already there must have the same content: the raw area holds the source of truth (DR-07).
    """
    wanted = _wanted_files(ctx, folder)
    missing = [
        source.name for source, target in wanted.items() if not source.is_file() and not ctx.storage.exists(target)
    ]
    if missing:
        raise UsageError(f"These files are not in {folder} and not in the raw area: {', '.join(missing)}")
    present = {source: target for source, target in wanted.items() if source.is_file()}
    # All comparisons come first, so a changed file stops the command before anything is copied.
    new = [source for source, target in present.items() if not _is_stored(ctx, source, target)]
    for source in new:
        with source.open("rb") as file:
            ctx.storage.write(present[source], file)
        log_event("raw_file_added", file=source.name, place=present[source])
    log_event("add_raw_finished", new=len(new), already_there=len(present) - len(new))
    return len(new)


def _wanted_files(ctx: Context, folder: Path) -> dict[Path, str]:
    names = ctx.settings.source_files
    files = {
        folder / getattr(names, kind).format(vintage=vintage): raw_loan_path(ctx.settings, kind, vintage)
        for vintage in ctx.vintages
        for kind in KINDS
    }
    files[folder / names.mortgage_rate] = raw_mortgage_rate_path(ctx.settings)
    # Saved BLS responses are optional: fetch-bls makes them if there are none.
    for response in sorted((folder / "bls").glob("retrieved_at=*/part-*.json")):
        files[response] = f"{RAW_UNEMPLOYMENT_FOLDER}/{response.parent.name}/{response.name}"
    return files


def _is_stored(ctx: Context, source: Path, target: str) -> bool:
    if not ctx.storage.exists(target):
        return False
    with source.open("rb") as new, ctx.storage.open(target) as stored:
        if _checksum(new) != _checksum(stored):
            raise PipelineError(f"{source.name} differs from the file in the raw area. Nothing was copied")
    return True


def _checksum(file: BinaryIO | io.IOBase) -> str:
    digest = hashlib.sha256()
    while block := file.read(1 << 20):
        digest.update(block)
    return digest.hexdigest()
