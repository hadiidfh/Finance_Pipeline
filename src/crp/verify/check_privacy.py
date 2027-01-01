"""Check 9: no key, no loan ID and no source line in outputs, ops tables and files of the repository."""

import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator

from crp.common.masking import SECRET_VARIABLES
from crp.common.settings import REPOSITORY
from crp.verify.area import Area
from crp.verify.outcome import Part, compared, failed
from crp.verify.scenario import Scenario

# Wider than the published form, because a wrong loan ID (quarter 5) is private as well.
_LOAN_ID = re.compile(r"(?<![A-Za-z0-9])[A-Z]\d{2}Q\d{8}(?!\d)")
# A part of a source line is private as well, for example its last fields.
_SOURCE_LINE = re.compile(r"(?:\|[^\n|]*){10,}")
_FOLDERS = ("config", "dags", "docs", "evidence", "infra", "sql", "src", "tests", "tools")


def check(scenario: Scenario) -> Iterator[Part]:
    keys = [scenario.key, *(os.environ.get(name, "") for name in SECRET_VARIABLES)]
    outputs = {f"output of {command.label}": [command.output] for command in scenario.all_commands()}
    yield find_leaks("outputs of commands", outputs, keys)
    stage = "measures" if "measures" in scenario.stages else "second"
    tables = {
        name: [value for row in scenario.table(stage, name) for value in row.values() if isinstance(value, str)]
        for name in scenario.table_names(stage, "ops.")
    }
    yield find_leaks("ops tables", tables, keys)
    yield _keys_in_files(scenario.areas.values(), [key for key in keys if key])
    yield _repository()


def find_leaks(what: str, texts: dict[str, Iterable[str]], keys: Iterable[str]) -> Part:
    """Name the place and the kind of every leak, never the text."""
    present = [key for key in keys if key]
    differences = []
    for place, values in texts.items():
        for number, line in enumerate((line for value in values for line in value.splitlines()), start=1):
            kinds = {
                "a key": any(key in line for key in present),
                "a loan ID": bool(_LOAN_ID.search(line)),
                "a part of a source line": bool(_SOURCE_LINE.search(line)),
            }
            differences += [f"{place}, line {number}: {kind}" for kind, found in kinds.items() if found]
    return compared(f"{what} without private content", len(texts), differences)


def _keys_in_files(areas: Iterable[Area], keys: list[str]) -> Part:
    """Search every file that the runs left behind: raw answers, tables, checkpoints, messages and exports."""
    wanted = [key.encode() for key in keys]
    total, differences = 0, []
    for area in areas:
        for place, content in _files_of(area):
            total += 1
            if any(key in content for key in wanted):
                differences.append(f"{place}: holds a key")
    return compared("files of the test areas without a key", total, differences)


def _files_of(area: Area) -> Iterator[tuple[str, bytes]]:
    for path in area.storage.list_files(""):
        with area.storage.open(path) as file:
            yield path, file.read()
    for folder in (area.settings.folders.work, area.settings.folders.export):
        for path in folder.rglob("*"):
            if path.is_file():
                yield str(path.relative_to(folder)), path.read_bytes()


def _repository() -> Part:
    """Run tools/privacy_check.py. Inside the container image there is no Git, so there it reads the folders."""
    tool = [sys.executable, str(REPOSITORY / "tools" / "privacy_check.py")]
    if (REPOSITORY / ".git").exists():
        commands = [tool]
    else:
        commands = [[*tool, "--in", folder] for folder in _FOLDERS if (REPOSITORY / folder).is_dir()]
    checked, differences = 0, []
    for command in commands:
        done = subprocess.run(command, cwd=REPOSITORY, capture_output=True, text=True, check=False)
        *found, summary = done.stdout.splitlines() or [""]
        if not (numbers := re.match(r"(\d+) files checked", summary)):
            return failed("files of the repository", "tools/privacy_check.py did not finish")
        checked += int(numbers[1])
        differences += found if done.returncode else []
    return compared("files of the repository without private content", checked, differences)
