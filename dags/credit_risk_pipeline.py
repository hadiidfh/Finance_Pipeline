"""The steps of a run as tasks of Airflow (CMP-09, Technical Design §6.6).

This file holds the order of the steps and nothing else. Every task calls `python -m crp <step>`. The command itself
repeats a connection error three times with growing waits, and it never repeats a failed check. Airflow cannot tell
these two apart, so it has no retries of its own here.

`close_run` always runs, and Airflow judges a run by its last task. That is why `close-run` fails when a step
failed (R5).

The pipeline has a Python environment of its own, because Airflow and PySpark need different packages:

- `CRP_PYTHON`: the Python of the pipeline (default: python)
- `CRP_ENV`: the settings to use (default: prod)
"""

import os

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, Param

# Task -> its step of the command, and the tasks before it.
STEPS = {
    "check_files": ("check-files", []),
    "produce_messages": ("produce", ["check_files"]),
    "load_bronze": ("load-bronze", ["produce_messages"]),
    "fetch_bls": ("fetch-bls", ["check_files"]),
    "load_economic": ("load-economic", ["fetch_bls"]),
    "build_silver": ("build-silver", ["load_bronze", "load_economic"]),
    "check_silver": ("check-silver", ["build_silver"]),
    "build_dimensions": ("build-dimensions", ["check_silver"]),
    "build_facts": ("build-facts", ["build_dimensions"]),
    "build_measures": ("build-measures", ["build_facts"]),
    "check_gold": ("check-gold", ["build_measures"]),
    "build_public": ("build-public", ["check_gold"]),
    "export_parquet": ("export", ["build_public"]),
}
# Airflow checks the parameters and the run identifier before a run starts, so nothing else can get into the command.
# In the mode measures-only, the command skips the steps before Gold by itself.
COMMAND = (
    '"$CRP_PYTHON" -m crp %s --env "$CRP_ENV" --run-id "{{ run_id }}" --mode {{ params.mode }}'
    "{%% if params.vintages %%} --vintage {{ params.vintages | join(' ') }}{%% endif %%}"
)
ENVIRONMENT = {"CRP_PYTHON": os.environ.get("CRP_PYTHON", "python"), "CRP_ENV": os.environ.get("CRP_ENV", "prod")}

with DAG(
    dag_id="credit_risk_pipeline",
    description="From the loan files of Freddie Mac to the measures of the report",
    doc_md=__doc__,
    schedule=None,
    catchup=False,
    max_active_runs=1,
    # Every task starts Spark, and the memory of the server is planned for one of them.
    max_active_tasks=1,
    params={
        "vintages": Param([], type="array", items={"type": "integer"}, description="Empty: all of the settings"),
        "mode": Param("full", enum=["full", "measures-only"], description="measures-only starts from Silver"),
    },
) as dag:
    tasks = {
        name: BashOperator(task_id=name, bash_command=COMMAND % step, env=ENVIRONMENT, append_env=True)
        for name, (step, _) in STEPS.items()
    }
    for name, (_, before) in STEPS.items():
        tasks[name].set_upstream([tasks[other] for other in before])
    close_run = BashOperator(
        task_id="close_run",
        bash_command=COMMAND % "close-run",
        env=ENVIRONMENT,
        append_env=True,
        trigger_rule="all_done",
    )
    close_run.set_upstream(list(tasks.values()))
