# A complete run

The owner copies the source files into the storage area and starts one command. It checks, sends, loads, cleans, calculates, checks again and exports.

## Sub-features

- `add-raw` copies the files unchanged.
- `run` does all 14 steps in order and stops at the first failure.
- `run-records` keeps steps, checks, compared totals and KPIs of the run.
- `private-export` writes the measures, dimensions and run records as Parquet files.

## How to get to it (user POV)

- `python -m crp add-raw --from <folder>`, then `python -m crp run`.
- One step at a time with the same `--run-id`: `python -m crp check-files`, `produce`, ... The order is in `python -m crp --help`.
- With Kafka and S3 storage: the same commands without `--source files`.

## Driving it with python -m crp

Preconditions: the baseline of the [index](README.md).

- **Copy the files.** `python -m crp add-raw --env dev --source files --from $CRP_HOME/files`. The last line says `"new": 9`.
- **Run.** `python -m crp run --env dev --source files --run-id look-1`. Exit code 0. Fourteen lines `task_finished` with `succeeded`.
- **KPIs.** Five lines `"event": "kpi"`. KPI-01, 03, 04 and 05 say `"passed": true`. KPI-02 has nothing to compare in a first run.
- **Export.** `ls $CRP_HOME/dev/main/export/private $CRP_HOME/dev/main/export/public`. Seven `agg_` files on the private side, seven `pub_` files on the public side.
- **Proof.** The output of the run and the row counts of the exported files.

## Gotchas

- `--source kafka` is the default. Without `--source files` the command looks for the services and ends with exit code 75 if they do not answer.
- The made-up data gives warnings on purpose. `check_failed` with `"severity": "warn"` is not a failure.
- The numbers are made up. They say nothing about real mortgages.
