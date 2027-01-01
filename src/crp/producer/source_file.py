"""Read a loan file once and describe it: checksum, number of lines, and lines with a wrong layout."""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO

SEPARATOR = b"|"


@dataclass(frozen=True)
class FileFacts:
    checksum: str
    lines: int
    bad_lines: int
    first_bad_line: int | None


def read_lines(file: BinaryIO) -> Iterator[bytes]:
    """Give every line with its line ending. pyarrow streams have no line iterator of their own."""
    rest = b""
    while block := file.read(1 << 20):
        lines = (rest + block).split(b"\n")
        rest = lines.pop()
        for line in lines:
            yield line + b"\n"
    if rest:
        yield rest


def inspect(file: BinaryIO, expected_fields: int) -> FileFacts:
    """Count the fields of every line. Empty fields at the end of a line count too (CTL-04)."""
    digest = hashlib.sha256()
    lines = bad_lines = 0
    first_bad_line = None
    for lines, line in enumerate(read_lines(file), start=1):
        digest.update(line)
        if line.count(SEPARATOR) != expected_fields - 1 or not _is_text(line):
            bad_lines += 1
            first_bad_line = first_bad_line or lines
    return FileFacts(digest.hexdigest(), lines, bad_lines, first_bad_line)


def _is_text(line: bytes) -> bool:
    try:
        line.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\x00" not in line
