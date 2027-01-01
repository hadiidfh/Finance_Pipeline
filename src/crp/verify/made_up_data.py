"""The made-up files and their expected results, as tools/make_fixture.py writes them."""

import importlib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

from crp.common.settings import REPOSITORY


@dataclass(frozen=True)
class MadeUpData:
    folder: Path

    @cached_property
    def expected(self) -> dict[str, Any]:
        return json.loads((self.folder / "expected.json").read_text(encoding="utf-8"))

    def lines(self, file: str) -> list[str]:
        """Return the lines of a loan file. Line 1 is at position 0."""
        return (self.folder / file).read_text(encoding="utf-8").removesuffix("\n").split("\n")

    @cached_property
    def planted_rows(self) -> dict[tuple[str, int], dict[str, Any]]:
        """Return the rows that are not clean, by file and line number."""
        return {(row["source_file"], row["line_no"]): row for row in self.expected["rows"]}


def make_data(folder: Path) -> MadeUpData:
    """Run the generator as a separate program."""
    command = [sys.executable, str(REPOSITORY / "tools" / "make_fixture.py"), "--out", str(folder)]
    subprocess.run(command, check=True, capture_output=True, cwd=REPOSITORY)
    return MadeUpData(folder)


def write_variant(data: MadeUpData, folder: Path, replaced_file: str | None = None, with_bls: bool = True) -> Path:
    """Copy the files. Take one from the folder bad/ or changed/, or leave out the saved BLS responses."""
    shutil.copytree(data.folder, folder)
    if replaced_file:
        shutil.copyfile(data.folder / replaced_file, folder / Path(replaced_file).name)
    if not with_bls:
        shutil.rmtree(folder / "bls")
    return folder


def write_clean_copy(data: MadeUpData, folder: Path) -> Path:
    """Copy the files, but the loan files without the lines that go to quarantine.

    On this copy the stored tables and tools/control_totals.py must agree in every number.
    """
    shutil.copytree(data.folder, folder)
    for file in data.expected["files"]:
        kept = [
            line
            for number, line in enumerate(data.lines(file), start=1)
            if not data.planted_rows.get((file, number), {}).get("quarantine")
        ]
        (folder / file).write_text("".join(f"{line}\n" for line in kept), encoding="utf-8", newline="\n")
    return folder


def write_root_for_clean_copy(data: MadeUpData, folder: Path) -> Path:
    """Make a repository root with other expected loan counts. Everything else is a link to the real one."""
    folder.mkdir()
    for path in REPOSITORY.iterdir():
        if path.name != "config":
            (folder / path.name).symlink_to(path, target_is_directory=path.is_dir())
    shutil.copytree(REPOSITORY / "config", folder / "config")
    clean_loans = {int(vintage): facts["clean_loans"] for vintage, facts in data.expected["vintages"].items()}
    for env in ("dev", "ci"):
        path = folder / "config" / f"{env}.yaml"
        settings = yaml.safe_load(path.read_text(encoding="utf-8")) | {"expected_loans": clean_loans}
        path.write_text(yaml.safe_dump(settings), encoding="utf-8")
    return folder


def load_tool(name: str) -> ModuleType:
    """Load a program of tools/, which is not a package. These programs share no code with the pipeline."""
    folder = str(REPOSITORY / "tools")
    if folder not in sys.path:
        sys.path.append(folder)
    return importlib.import_module(name)
