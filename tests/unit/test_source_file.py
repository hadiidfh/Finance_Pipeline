"""Every line of a source file is checked before anything is sent (CTL-04)."""

import hashlib
import io

import pytest

from crp.producer.source_file import inspect, read_lines


@pytest.mark.parametrize(
    ("content", "lines", "bad", "first"),
    [
        (b"a|b|c\nd|e|f\n", 2, 0, None),
        (b"a|b|c\nd|e|f", 2, 0, None),  # no line ending at the end of the file
        (b"a|b|c\r\nd|e|\r\n", 2, 0, None),
        (b"||\n||\n", 2, 0, None),  # empty fields at the end count too
        (b"a|b|c\nd|e\n", 2, 1, 2),
        (b"a|b|c|d\na|b|c\na\n", 3, 2, 1),
        (b"a|b|c\n\na|b|c\n", 3, 1, 2),  # an empty line in the middle
        (b"a|b|\xff\n", 1, 1, 1),  # not UTF-8
        (b"a|b|\x00\n", 1, 1, 1),
        (b"", 0, 0, None),
    ],
)
def test_lines_with_another_layout_are_found(content: bytes, lines: int, bad: int, first: int | None) -> None:
    facts = inspect(io.BytesIO(content), expected_fields=3)
    assert (facts.lines, facts.bad_lines, facts.first_bad_line) == (lines, bad, first)
    assert facts.checksum == hashlib.sha256(content).hexdigest()


def test_lines_across_two_blocks_stay_whole() -> None:
    line = b"x" * 700_000 + b"\n"
    assert list(read_lines(io.BytesIO(line * 4))) == [line] * 4
