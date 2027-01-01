"""Check 1: the linters and pytest pass."""

import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from crp.common.settings import REPOSITORY
from crp.verify.outcome import Part, Status, failed, not_built

_TIMEOUT_SECONDS = 3600
# How ruff, pytest and sqlfluff begin a line that names a problem.
_PLACE = re.compile(r"\S+:\d+:\d+: |FAILED |ERROR|== |L:")


def check(home: Path, with_containers: bool) -> Iterator[Part]:
    yield _command("ruff check", home, "ruff", "check", "--output-format", "concise", ".")
    yield _command("ruff format", home, "ruff", "format", "--check", "--output-format", "concise", ".")
    if any((REPOSITORY / "sql").rglob("*.sql")):
        yield _command("sqlfluff", home, "sqlfluff", "lint", "sql")
    else:
        yield not_built("sqlfluff", ["the SQL files"])
    selection = [] if with_containers else ["-m", "not containers"]
    yield run_pytest(home, *selection)


def run_pytest(home: Path, *selection: str) -> Part:
    return _command("pytest", home, "pytest", "-q", "--tb=no", "-p", "no:cacheprovider", *selection)


def _command(name: str, home: Path, module: str, *arguments: str) -> Part:
    done = subprocess.run(
        [sys.executable, "-m", module, *arguments],
        cwd=REPOSITORY,
        env=os.environ | {"CRP_HOME": str(home), "PYTHONPATH": str(REPOSITORY / "src"), "RUFF_NO_CACHE": "true"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        timeout=_TIMEOUT_SECONDS,
        check=False,
    )
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    summary = lines[-1].strip("= ") if lines else "no output"
    if done.returncode == 0:
        return Part(Status.PASS, f"{name}: {summary}")
    places = [line for line in lines if _PLACE.match(line)]
    return Part(Status.FAIL, f"{name}: {summary}", tuple(places)) if places else failed(name, summary)
