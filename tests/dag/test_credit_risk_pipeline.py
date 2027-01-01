"""The Airflow DAG, without a running Airflow server.

Airflow has a Python environment of its own (see the job "dag" in ci.yml). Without Airflow, these tests are skipped.
"""

import ast
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("airflow.sdk", reason="Airflow is not installed in this environment")

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY / "dags"))

from credit_risk_pipeline import STEPS, dag  # noqa: E402 - only with Airflow

# Takes the place of the Python of the pipeline. It writes down every call and fails like the real command would.
STAND_IN = """#!/bin/sh
echo "$@" >> "$CALLS"
if [ "$3" = "$FAILING_STEP" ]; then exit 3; fi
if [ "$3" = "close-run" ] && [ -n "$FAILING_STEP" ]; then exit 1; fi
"""


def test_the_order_is_the_one_of_the_technical_design() -> None:
    """Technical Design §6.6: the table names every task and the tasks before it."""
    text = (REPOSITORY / "docs" / "technical-design.md").read_text(encoding="utf-8")
    table = text.partition("### 6.6")[2].partition("### 6.7")[0]
    rows = re.findall(r"^\| ([a-z_, ]+) \| ([^|]+) \|", table, re.MULTILINE)
    design = {name: before for names, before in rows for name in names.split(", ")}
    assert design.keys() == {task.task_id for task in dag.tasks}
    for name, before in design.items():
        earlier = dag.get_task(name).get_flat_relative_ids(upstream=True)
        wanted = design.keys() - {name} if before == "All tasks" else set(re.findall(r"[a-z]+_[a-z]+", before))
        assert wanted <= earlier, name


def test_every_step_of_the_command_is_a_task() -> None:
    tree = ast.parse((REPOSITORY / "src" / "crp" / "tasks.py").read_text(encoding="utf-8"))
    steps = next(
        [ast.literal_eval(key) for key in node.value.keys]
        for node in tree.body
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "TASKS"
    )
    assert [*(step for step, _ in STEPS.values()), "close-run"] == steps


def test_one_manual_run_at_a_time_without_retries() -> None:
    assert dag.schedule is None
    assert (dag.max_active_runs, dag.max_active_tasks) == (1, 1)
    assert {task.retries for task in dag.tasks} == {0}


@pytest.fixture(scope="module")
def airflow_home(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """An empty Airflow with its database in a file."""
    home = tmp_path_factory.mktemp("airflow")
    stand_in = home / "python"
    stand_in.write_text(STAND_IN, encoding="utf-8")
    stand_in.chmod(stand_in.stat().st_mode | stat.S_IXUSR)
    variables = os.environ | {
        "AIRFLOW_HOME": str(home),
        "AIRFLOW__CORE__DAGS_FOLDER": str(REPOSITORY / "dags"),
        "AIRFLOW__CORE__LOAD_EXAMPLES": "False",
        "CRP_PYTHON": str(stand_in),
        "CRP_ENV": "ci",
    }
    airflow(variables, "db", "migrate")
    return variables


def airflow(variables: dict[str, str], *arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "airflow", *arguments]
    return subprocess.run(command, env=variables, capture_output=True, text=True, check=False, timeout=300)


@pytest.mark.parametrize(
    ("failing_step", "called"),
    [("", 14), ("build-silver", 7)],  # six steps come before build-silver or beside it, and close-run always runs
)
@pytest.mark.tc(21)
def test_a_failed_step_gives_a_failed_run(
    airflow_home: dict[str, str], tmp_path: Path, failing_step: str, called: int
) -> None:
    variables = airflow_home | {"CALLS": str(tmp_path / "calls.txt"), "FAILING_STEP": failing_step}
    parameters = '{"vintages": [2015, 2020], "mode": "full"}'
    done = airflow(variables, "dags", "test", "credit_risk_pipeline", "--conf", parameters)
    calls = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    assert (done.returncode == 0) == (failing_step == ""), done.stdout[-2000:] + done.stderr[-2000:]
    assert len(calls) == called
    assert calls[-1].split()[:3] == ["-m", "crp", "close-run"]
    assert all(call.endswith("--mode full --vintage 2015 2020") for call in calls)
    assert len({call.partition("--run-id ")[2].split()[0] for call in calls}) == 1
