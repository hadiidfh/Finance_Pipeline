"""Download the Java libraries for Spark once, and check every file against its checksum.

    python tools/get_jars.py                    all libraries (about 665 MB, needed for Kafka and S3)
    python tools/get_jars.py --groups delta     only Delta Lake (about 9 MB, enough for --source files)

Files that are already there with the right checksum are kept. A run of the pipeline never downloads anything.
"""

import argparse
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

MAVEN = "https://repo1.maven.org/maven2"
LIST = Path(__file__).with_name("jars.sha256")
GROUPS = ("delta", "kafka", "s3")


def wanted_jars(groups: list[str]) -> list[tuple[str, str]]:
    """Return (checksum, path in the Maven repository) for each library of the groups."""
    lines = [line.split() for line in LIST.read_text(encoding="utf-8").splitlines() if line[:1] not in ("", "#")]
    return [(checksum, path) for group, checksum, path in lines if group in groups]


def has_checksum(file: Path, checksum: str) -> bool:
    if not file.is_file():
        return False
    with file.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest() == checksum


def download(path: str, checksum: str, folder: Path) -> str:
    """Bring one library to the folder and return what happened."""
    target = folder / Path(path).name
    if has_checksum(target, checksum):
        return "already there"
    unfinished = target.with_suffix(".unfinished")
    with urllib.request.urlopen(f"{MAVEN}/{path}", timeout=120) as answer, unfinished.open("wb") as file:
        while block := answer.read(1 << 20):
            file.write(block)
    if not has_checksum(unfinished, checksum):
        unfinished.unlink()
        raise SystemExit(f"{target.name}: the checksum is wrong. Nothing was stored")
    unfinished.replace(target)
    return "downloaded"


def main() -> int:
    parser = argparse.ArgumentParser(description="Download the Java libraries for Spark once.")
    default = Path(os.environ.get("CRP_JARS_DIR", "~/.crp/jars")).expanduser()
    parser.add_argument("--to", type=Path, default=default, help=f"folder (default: {default})")
    parser.add_argument("--groups", nargs="+", choices=GROUPS, default=list(GROUPS))
    options = parser.parse_args()
    options.to.mkdir(parents=True, exist_ok=True)
    for checksum, path in wanted_jars(options.groups):
        print(f"{Path(path).name}: {download(path, checksum, options.to)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
