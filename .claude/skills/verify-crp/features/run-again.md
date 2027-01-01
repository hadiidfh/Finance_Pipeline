# Run again and recover

Every run and every step can be repeated. Nothing is stored twice, and the last good export stays until a new one is complete.

## Sub-features

- `same-files` runs again with files that are already loaded.
- `one-vintage` loads one year again. The measures still cover all years.
- `measures-only` starts from Silver, for example after a change of a rule.
- `after-a-stop` goes on after an interruption.
- `gates` keep a single step from going around a failed check.

## How to get to it (user POV)

- `python -m crp run` a second time, or with `--vintage 2015`, or with `--mode measures-only`.
- One step with the `--run-id` of an earlier run.

## Driving it with python -m crp

Preconditions: [a complete run](complete-run.md) with the run identifier `look-1`.

- **Again.** `python -m crp run --env dev --source files --run-id look-2`. KPI-02 says that 0 rows and $0.00 differ from `look-1`.
- **Measures only.** `python -m crp run --env dev --source files --mode measures-only --run-id look-3`. Seven steps run, from `build-dimensions` to `close-run`. KPI-02 stays at 0.
- **A step without its check.** `python -m crp build-measures --env dev --source files --run-id by-hand`, then `python -m crp export --env dev --source files --run-id by-hand`. The export ends with exit code 1, "must come from one run", and keeps its files. After `build-public` with the same identifier it ends with exit code 3, "check-gold has not checked the measures of run by-hand". The next run with `--mode measures-only` repairs this.
- **Stop in the middle.** Start a run, press Ctrl+C after `build-silver` has started, then start it again. The second one ends with `succeeded` and KPI-02 is 0.
- **Proof.** Checksums or row counts of the exported `agg_` files before and after.

## Gotchas

- The columns `run_id`, `loaded_at` and `recorded_at` differ between runs. Leave them out of a comparison.
- Copying `$CRP_HOME` to another place breaks the reading position of Spark, which holds full paths. Use a new area instead.
