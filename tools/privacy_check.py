"""Look for private content in all files that Git tracks or would add (NFR-03, BRL-07, AC-22).

    python tools/privacy_check.py            tracked and new files of the repository
    python tools/privacy_check.py --in DIR   every file below a folder, for example logs or a public export

It reports the file, the line number and the kind of problem, never the text that it found.
Made-up loan IDs use sequence numbers from 9900000 upward. Every other ID-shaped text counts as real.
"""

import argparse
import re
import subprocess
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

FIRST_MADE_UP_SEQUENCE = 9_900_000
LOAN_ID = re.compile(rb"(?<![A-Za-z0-9])[FA]\d{2}Q[1-4](\d{7})(?!\d)")
# A loan file has 31 or 35 fields. A line of code or a table in a document has far fewer separators.
SEPARATORS_OF_A_SOURCE_LINE = 28
KEY_FORMS = {
    "private key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "BLS key": re.compile(rb"(?i)(?:BLS_API_KEY|registrationkey)[\"']?\s*[=:]\s*[\"']?[0-9a-f]{32}"),
    "AWS key": re.compile(rb"(?<![A-Z0-9])AKIA[A-Z0-9]{16}(?![A-Z0-9])"),
}
DATA_FILES = {".csv", ".parquet", ".xlsx", ".pbix", ".zip", ".gz", ".jar"}
# The two approved documents are archives with XML inside, so their content is read as well.
DOCUMENTS = {".docx"}


def files_of_repository() -> list[Path]:
    command = ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    names = subprocess.run(command, check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    return [Path(name) for name in names if name and Path(name).is_file()]


def problems_in(content: bytes) -> Iterator[tuple[int, str]]:
    """Give (line number, kind of problem) for one text."""
    for number, line in enumerate(content.split(b"\n"), start=1):
        if any(int(match.group(1)) < FIRST_MADE_UP_SEQUENCE for match in LOAN_ID.finditer(line)):
            yield number, "text in the form of a real loan ID"
        if line.count(b"|") >= SEPARATORS_OF_A_SOURCE_LINE:
            yield number, "text in the form of a source line"
        for kind, form in KEY_FORMS.items():
            if form.search(line):
                yield number, f"text in the form of a {kind}"


def problems_in_file(path: Path, data_files_allowed: bool) -> Iterator[str]:
    if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
        yield f"{path}: a file with keys"
        return
    if path.suffix in DATA_FILES and not data_files_allowed:
        yield f"{path}: a data file or archive"
        return
    for number, problem in problems_in(path.read_bytes()):
        yield f"{path}:{number}: {problem}"
    if path.suffix in DOCUMENTS:
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                # Word splits a text into runs. Without the tags the parts stand together again.
                text = re.sub(rb"<[^>]+>", b"", archive.read(member))
                for _, problem in problems_in(text):
                    yield f"{path} ({member}): {problem}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Look for private content. Prints places, never the content.")
    parser.add_argument("--in", dest="folder", type=Path, help="check every file below this folder instead")
    options = parser.parse_args()
    if options.folder:
        files = sorted(path for path in options.folder.rglob("*") if path.is_file())
    else:
        files = files_of_repository()
    found = [text for path in files for text in problems_in_file(path, data_files_allowed=bool(options.folder))]
    print("\n".join([*found, f"{len(files)} files checked, {len(found)} problems"]))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
