"""The storage area of one environment: a local folder or an S3 bucket, with the same calls for both."""

import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from pyarrow import fs

from crp.common.errors import UsageError
from crp.common.settings import Settings

_COPY_BYTES = 1 << 20


class Storage:
    """Files and tables below one root. Paths are relative to the root and use /."""

    def __init__(self, settings: Settings, source: str) -> None:
        root = settings.storage.files if source == "files" else settings.storage.kafka
        self.root = root.rstrip("/")
        self.is_s3 = self.root.startswith("s3a://")
        if self.is_s3:
            self._files, self._base = _s3(settings), self.root.removeprefix("s3a://")
        else:
            self.root = str(Path(self.root).absolute())
            self._files, self._base = fs.LocalFileSystem(), self.root

    def make_bucket(self) -> None:
        """Make the S3 bucket if it is missing. Spark makes folders, but no bucket."""
        if self.is_s3:
            self._files.create_dir(self._base.partition("/")[0])

    def spark_path(self, relative: str) -> str:
        """Return the address that Spark uses."""
        return f"{self.root}/{relative}" if self.is_s3 else f"file://{self.root}/{relative}"

    def exists(self, relative: str) -> bool:
        return self._files.get_file_info(self._path(relative)).type != fs.FileType.NotFound

    def list_files(self, relative: str) -> list[str]:
        """Return all files below a folder, sorted, relative to the root. A missing folder has none."""
        selector = fs.FileSelector(self._path(relative), recursive=True, allow_not_found=True)
        found = [info.path for info in self._files.get_file_info(selector) if info.is_file]
        return sorted(str(PurePosixPath(path).relative_to(PurePosixPath(self._base))) for path in found)

    def open(self, relative: str) -> BinaryIO:
        return self._files.open_input_stream(self._path(relative))

    def write(self, relative: str, source: BinaryIO) -> None:
        """Store a file under a new name. The name appears only after all bytes were written."""
        self._files.create_dir(str(PurePosixPath(self._path(relative)).parent), recursive=True)
        # An S3 object appears when it is complete. A local file needs a temporary name for that.
        unfinished = self._path(relative) if self.is_s3 else f"{self._path(relative)}.unfinished"
        with self._files.open_output_stream(unfinished) as target:
            shutil.copyfileobj(source, target, _COPY_BYTES)
        if not self.is_s3:
            self._files.move(unfinished, self._path(relative))

    @contextmanager
    def local_copy(self, relative: str, work: Path) -> Iterator[Path]:
        """Give a local path for a file. A file on S3 is copied first and removed afterwards."""
        if not self.is_s3:
            yield Path(self._path(relative))
            return
        work.mkdir(parents=True, exist_ok=True)
        copy = work / f"{os.getpid()}-{PurePosixPath(relative).name}"
        try:
            with self.open(relative) as source, copy.open("wb") as target:
                shutil.copyfileobj(source, target, _COPY_BYTES)
            yield copy
        finally:
            copy.unlink(missing_ok=True)

    def _path(self, relative: str) -> str:
        return f"{self._base}/{relative}"


def _s3(settings: Settings) -> fs.S3FileSystem:
    access_key, secret_key = s3_keys()
    scheme, _, host = settings.storage.s3_endpoint.partition("://")
    return fs.S3FileSystem(
        access_key=access_key,
        secret_key=secret_key,
        endpoint_override=host,
        scheme=scheme,
        region="us-east-1",
        allow_bucket_creation=True,
    )


def s3_keys() -> tuple[str, str]:
    """Read the storage keys. They are never part of a settings file (Technical Design §7.6)."""
    keys = os.environ.get("CRP_S3_ACCESS_KEY", ""), os.environ.get("CRP_S3_SECRET_KEY", "")
    if not all(keys):
        raise UsageError("CRP_S3_ACCESS_KEY and CRP_S3_SECRET_KEY must be set to reach the storage")
    return keys


def raw_loan_path(settings: Settings, kind: str, vintage: int) -> str:
    """Return the place of a loan file in the raw area (Technical Design §5.1)."""
    name = getattr(settings.source_files, kind).format(vintage=vintage)
    return f"raw/freddie_mac/release={settings.release}/vintage={vintage}/{name}"


def raw_mortgage_rate_path(settings: Settings) -> str:
    return f"raw/fred/mortgage_rate/{settings.source_files.mortgage_rate}"


RAW_UNEMPLOYMENT_FOLDER = "raw/bls/unemployment"
