"""Download the Java libraries for Spark once, and check every file against its checksum.

    python tools/get_jars.py                    all libraries (about 665 MB, needed for Kafka and S3)
    python tools/get_jars.py --groups delta     only Delta Lake (about 9 MB, enough for --source files)

Files that are already there with the right checksum are kept. A run of the pipeline never downloads anything.
"""

import argparse
import hashlib
import http.client
import itertools
import os
import shutil
import sys
import urllib.request
from pathlib import Path
from time import sleep

# Maven Central, and the copy of it that Google keeps. The checksums decide whether a file is right, not the server.
SERVERS = ("https://repo1.maven.org/maven2", "https://maven-central.storage-download.googleapis.com/maven2")
WAITS_SECONDS = (10, 30, 90)  # before attempt 2, 3 and 4, as in config/. The servers take turns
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
    problem = ""
    for wait, server in zip((0, *WAITS_SECONDS), itertools.cycle(SERVERS), strict=False):
        sleep(wait)
        try:
            with urllib.request.urlopen(f"{server}/{path}", timeout=120) as answer, unfinished.open("wb") as file:
                shutil.copyfileobj(answer, file, 1 << 20)
            if has_checksum(unfinished, checksum):
                unfinished.replace(target)
                return "downloaded"
            problem = "the checksum is wrong"
        except (OSError, http.client.HTTPException) as error:  # for example "HTTP Error 429: Too Many Requests"
            problem = str(error) or type(error).__name__
        unfinished.unlink(missing_ok=True)
        print(f"{target.name}: {problem} ({server})", flush=True)
    raise SystemExit(f"{target.name}: {problem}. This file was not stored. Start the command again later")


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
