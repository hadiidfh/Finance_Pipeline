"""Drive the real command through all situations that the checks need.

One run serves several checks, because every command starts Spark again. Nothing here decides PASS or FAIL.
"""

import secrets
from dataclasses import dataclass, field
from pathlib import Path

from crp.common.errors import PipelineError
from crp.common.settings import REPOSITORY
from crp.tasks import is_built
from crp.verify.area import AREA_PREFIX, Area, CommandResult
from crp.verify.made_up_data import (
    MadeUpData,
    load_tool,
    make_data,
    write_clean_copy,
    write_root_for_clean_copy,
    write_variant,
)
from crp.verify.stored_tables import read_rows, table_versions
from crp.verify.stored_totals import read_totals

# Nothing listens on this port. A test must never call the real API, also not after a mistake.
_NO_API = "http://127.0.0.1:9/"


@dataclass(frozen=True)
class Rejection:
    """A file that must be refused, and what the command did with it."""

    case: str
    file: str
    line_no: int
    reason_word: str
    command: CommandResult
    messages_before: int
    messages_after: int


@dataclass
class Scenario:
    env: str
    source: str
    home: Path
    key: str = field(default_factory=lambda: secrets.token_hex(16))
    areas: dict[str, Area] = field(default_factory=dict)
    commands: dict[str, CommandResult] = field(default_factory=dict)
    stages: dict[str, tuple[Area, dict[str, int]]] = field(default_factory=dict)
    problems: dict[str, str] = field(default_factory=dict)
    rejections: list[Rejection] = field(default_factory=list)
    messages_of_first_run: int = 0
    messages_of_second_run: int = 0
    # Requests to the stand-in for the BLS API, counted after each run.
    bls_requests: dict[str, int] = field(default_factory=dict)
    clean_totals: dict[int, dict] = field(default_factory=dict)
    # Why a part of the scenario stopped, if it did.
    stopped: str | None = None
    _rows: dict[tuple[str, str], list[dict[str, object]]] = field(default_factory=dict)

    def prepare(self) -> None:
        """Make the files and the areas. Areas read the environment variables, so no thread may run yet."""
        self.data: MadeUpData = make_data(self.home / "files")
        for name in ("main", "bad"):
            self._area(name)
        if self.can_run("build-measures"):
            self._area("clean", CRP_ROOT=str(write_root_for_clean_copy(self.data, self.home / "root-clean")))

    def drive_main_area(self) -> None:
        """The runs whose tables the checks compare with each other."""
        if self.can_run("fetch-bls"):
            with load_tool("bls_stand_in").BlsStandIn() as api:
                self._main_area(api.url, api.requests)
        else:
            self._main_area(_NO_API, [])

    def drive_other_areas(self) -> None:
        """Independent of the main area, so these commands may run beside it."""
        self._bad_file()
        if self.can_run("build-measures"):
            self._clean_copy()

    @staticmethod
    def can_run(*steps: str) -> bool:
        return all(is_built(step) for step in steps)

    # ---- What the checks use ----

    def table(self, stage: str, name: str) -> list[dict[str, object]]:
        """Return the rows of a table after one stage. A missing table is an error, not an empty result."""
        versions = self.versions(stage)
        if name not in versions:
            raise PipelineError(f"The table {name} does not exist after the {stage} run")
        if (stage, name) not in self._rows:
            self._rows[stage, name] = read_rows(self.stages[stage][0].storage, name, versions[name])
        return self._rows[stage, name]

    def table_names(self, stage: str, start: str) -> list[str]:
        return sorted(name for name in self.versions(stage) if name.startswith(start))

    def versions(self, stage: str) -> dict[str, int]:
        """Return the last commit of every table after a run. Later commits stay out of sight."""
        self.need(stage)
        return self.stages[stage][1]

    def need(self, stage: str) -> None:
        if stage not in self.stages:
            raise PipelineError(self.problems.get(stage) or self.stopped or f"The {stage} run did not take place")

    def command(self, name: str) -> CommandResult:
        if name not in self.commands:
            raise PipelineError(f"The command {name!r} was not reached. {self.why_not()}")
        return self.commands[name]

    def why_not(self) -> str:
        """Return why a part of the scenario is missing."""
        return self.problems.get("first") or self.stopped or ""

    def all_commands(self) -> list[CommandResult]:
        return [command for area in self.areas.values() for command in area.commands]

    def delete(self) -> None:
        for area in self.areas.values():
            area.delete()

    # ---- The situations ----

    def _main_area(self, api_url: str, requests: list[object]) -> None:
        """First run; the same files sent again before one load; a complete second run; the later steps alone."""
        area = self.areas["main"]
        area.variables["CRP_BLS_URL"] = api_url
        # Without a saved BLS response, so that the first run has to ask for one.
        folder = write_variant(self.data, self.home / "files-main", with_bls=False)
        area.run("add-raw", "--from", str(folder))
        if not self._run(area, "first", "run"):
            self.problems |= dict.fromkeys(("second", "measures"), f"not reached: {self.problems['first']}")
            return
        self.messages_of_first_run = area.count_messages()
        self.bls_requests["first"] = len(requests)
        # Another run sends the same files, so the next load finds every line twice. Then a step is repeated inside one
        # run, as after a connection error. With --source files the repeated step replaces its own message files.
        area.run("produce", run_id="verify-again")
        area.run("produce", run_id="verify-second")
        self._run(area, "second", "run")
        self.messages_of_second_run = area.count_messages() - self.messages_of_first_run
        self.bls_requests["second"] = len(requests)
        if self.can_run("build-measures"):
            self._run(area, "measures", "run", "--mode", "measures-only")
        self._changed_file(area)

    def _changed_file(self, area: Area) -> None:
        area.replace_raw_file("origination", 2007, self.data.folder / "changed" / "sample_orig_2007.txt")
        self._reject(area, "other content under the same name", "changed/sample_orig_2007.txt", "content")

    def _bad_file(self) -> None:
        area = self.areas["bad"]
        folder = write_variant(self.data, self.home / "files-bad", "bad/sample_perf_2007.txt")
        area.run("add-raw", "--from", str(folder), "--vintage", "2007")
        self._reject(area, "one line without its last column", "bad/sample_perf_2007.txt", "35 fields")

    def _reject(self, area: Area, case: str, file: str, reason_word: str) -> None:
        planted = next(entry for entry in self.data.expected["rejected_files"] if entry["source_file"] == file)
        before = area.count_messages()
        command = area.run("run", "--vintage", "2007", run_id=f"verify-{file.partition('/')[0]}")
        self.rejections.append(
            Rejection(case, Path(file).name, planted["line_no"], reason_word, command, before, area.count_messages())
        )

    def _clean_copy(self) -> None:
        """A complete run without quarantined rows, for the comparison with the control totals."""
        area = self.areas["clean"]
        folder = write_clean_copy(self.data, self.home / "files-clean")
        area.run("add-raw", "--from", str(folder))
        if self._run(area, "clean", "run"):
            self.clean_totals = read_totals(area.env, area.source, area.variables, self.home / "totals.json")

    # ---- Helpers ----

    def _area(self, name: str, **variables: str) -> Area:
        own = {
            "CRP_HOME": str(self.home / "home"),
            "CRP_AREA": f"{AREA_PREFIX}{secrets.token_hex(4)}-{name}",
            "CRP_ROOT": str(REPOSITORY),
            "PYTHONPATH": str(REPOSITORY / "src"),
            "BLS_API_KEY": self.key,
            "CRP_BLS_URL": _NO_API,
        }
        self.areas[name] = Area(self.env, self.source, own | variables)
        return self.areas[name]

    def _run(self, area: Area, stage: str, task: str, *options: str) -> bool:
        """Run a command and remember the tables that it leaves, or why it failed."""
        command = self.commands[stage] = area.run(task, *options, run_id=f"verify-{stage}")
        if command.exit_code == 0:
            self.stages[stage] = area, table_versions(area.storage)
        else:
            self.problems[stage] = f"the {stage} run ended with exit code {command.exit_code}: {command.error}"
        return command.exit_code == 0
