# Verification map of the pipeline

What the owner can do with the command, and how to see that it works. Read this page first, then the page of the feature.

## Baseline

- Linux or WSL, in the project folder, with the environment of the README active (`source ~/.crp/activate` if that file exists).
- An area of your own, so that nobody else's tables are touched: `export CRP_HOME=$(mktemp -d)`.
- Made-up files: `python tools/make_fixture.py --out $CRP_HOME/files`. `expected.json` in that folder holds the planned results.
- `--env dev --source files` keeps everything in local folders. It needs no container and no key.

## Conventions

- Take the commands as they are written. Add `--run-id <name>` when a later step has to find the run.
- The output is one JSON object per line. The last line of a good run has `"event": "run_finished"` and `"status": "succeeded"`.
- Read tables back with the snippet in `docs/runbook.md` §1, or read the Parquet files below `$CRP_HOME/dev/main/export`.
- Remove `$CRP_HOME` at the end. Keep the output as proof.
- Never print a line of a real loan file. Report counts, file names and line numbers.

## Features

- [A complete run](complete-run.md): from the source files to the export.
- [Run again and recover](run-again.md): the same files twice, single steps, a stop in the middle.
- [Reject wrong files](wrong-files.md): layout, missing files, changed files.
- [The public export](public-export.md): what outsiders may see.
