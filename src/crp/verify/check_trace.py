"""Check 6: every measure leads through its run to the source files, their checksum and the run that loaded them."""

import hashlib
from collections.abc import Iterator

from crp.verify.outcome import Part, compared, not_built
from crp.verify.scenario import Scenario


def check(scenario: Scenario) -> Iterator[Part]:
    if not scenario.can_run("build-measures"):
        yield not_built("run_id of every measure", ["build-measures"])
        return
    checksums = {file: checksum(scenario, file) for file in scenario.data.expected["files"]}
    for stage in ("second", "measures"):
        runs = {
            (name, row["run_id"])
            for name in scenario.table_names(stage, "gold.agg_")
            for row in scenario.table(stage, name)
        }
        wanted_run = f"verify-{stage}"
        differences = [
            f"{name}: rows of another run than {wanted_run}" for name, run in sorted(runs, key=str) if run != wanted_run
        ]
        yield compared(f"tables whose rows carry the run {wanted_run}", len(runs), differences)
        yield trace(
            wanted_run,
            scenario.table(stage, "ops.run_input"),
            scenario.table(stage, "ops.source_manifest"),
            checksums,
        )


def checksum(scenario: Scenario, file: str) -> str:
    return hashlib.sha256((scenario.data.folder / file).read_bytes()).hexdigest()


def trace(run_id: str, run_input: list[dict], manifest: list[dict], checksums: dict[str, str]) -> Part:
    """Follow one run: run_input names file, checksum and loading run; the manifest of that run confirms them."""
    inputs = {row["source_file"]: row for row in run_input if row["run_id"] == run_id}
    sent = {(row["run_id"], row["source_file"], row["checksum"]) for row in manifest if row["status"] == "sent"}
    differences = []
    for file, wanted in checksums.items():
        row = inputs.get(file)
        if row is None:
            differences.append(f"{run_id}: ops.run_input does not name {file}")
        elif row["checksum"] != wanted:
            differences.append(f"{run_id}: {file} has another checksum than the file")
        elif (row["loaded_by_run_id"], file, wanted) not in sent:
            differences.append(f"{run_id}: no messages of {file} in the manifest of the run that loaded it")
    return compared(f"source files found for the run {run_id}", len(checksums), differences)
