# Runbook

What to do when a run stops. All commands are for the project folder with the environment of the [README](../README.md) active.

## 1. Find out what happened

The last lines of the output are enough in most cases. Every line of the pipeline is JSON, without loan data and without keys. Java and the Kafka client add a few lines of their own, for example "Coordinator load in progress: retrying" shortly after Kafka has started. They need no action.

| Line | What it tells |
|---|---|
| `check_failed` | Name of the check, rule, table, vintage, number of wrong rows and what is wrong |
| `command_failed` | The reason for the stop and the line of code |
| `run_finished` | Which steps failed and which did not run |

| Exit code | Meaning | First action |
|---|---|---|
| 0 | Everything succeeded | None |
| 1 | An error in a step | Read `command_failed`, then section 2 |
| 2 | Wrong command or setting | The message names the option, setting or variable |
| 3 | A blocking check failed | Look at the data first. The step is never repeated by itself |
| 4 | A step is not built yet | |
| 75 | No connection to Kafka, the storage or the BLS API, also after three more attempts | Start the services, then run again |
| 130 | Interrupted with Ctrl+C. It can take about ten seconds until the command has stopped. The run has no row `whole run` in `ops.run_log` | Run again |

The details of every run stay in the storage area:

| Table | Content |
|---|---|
| `ops.run_log` | Steps with status, times, rows and the masked error. The row `whole run` has the final status |
| `ops.dq_result` | Every check, the number of rows per tag, and the KPIs |
| `ops.reconciliation_result` | Both sides of every comparison and their difference |
| `ops.source_manifest` | Every file that was sent, with checksum, lines and messages |
| `ops.run_input` | The files behind the measures of a run |

To read a table of a run without containers:

```bash
python - <<'PY'
from crp.common.context import Context
from crp.common.settings import load_settings
ctx = Context(load_settings("dev"), "look-around", (2007,), source="files")
ctx.tables.read("ops.dq_result").where("NOT passed").select("run_id", "severity", "name", "vintage", "detail").show(50, False)
PY
```

## 2. Run again

**A run can always be started again with the same command.** No step adds rows twice, and the last export stays in place until a new one is complete.

| Situation | What to do |
|---|---|
| The computer stopped in the middle, or a service was not reachable | Start the same command again |
| Only one vintage has to be loaded again | `python -m crp run --vintage 2015 ...` The measures are calculated for all vintages |
| Only a business rule or a limit changed | `python -m crp run --mode measures-only ...` It starts from Silver |
| One step was repeated by hand or by Airflow | Use the same `--run-id`. The latest result of a check counts |
| "Java heap space", "Not enough memory to build and broadcast the table", or the container was stopped with exit code 137 | The memory was too small. Run one vintage after the other (`--vintage 2007`, then the next), or raise `spark.driver_memory` in `config/<environment>.yaml`. Java needs about 1 GB more than this value |

"Another run is active in the area" means that a second `run` was started for the same tables. Wait for the first one.

A step that is started alone cannot go around a failed check:

| Message | Reason | What to do |
|---|---|---|
| Bronze is not complete for ... | `load-bronze` did not find every line of the file | Run the vintage again from the start |
| Silver has not passed check-silver for ... | `build-silver` was interrupted, or a check failed after it | Run the vintage again from the start |
| Nothing is exported: run ... has failed blocking checks | `check-gold` or `build-public` failed for these measures | Find the cause, then run with `--mode measures-only` |
| The measures and their public version must come from one run | A run stopped while the measures were being replaced | Run with `--mode measures-only` |

## 3. Checks that stop a run

| Check | What it means | Where to look |
|---|---|---|
| `file_present` | A file is missing in the raw area | Copy it with `add-raw` |
| `dq_field_count` | A line does not have 31 or 35 fields, or the file is empty. The message has the line number. Nothing was sent | Download the file again. If it is the same, the layout changed: compare it with the user guide of Freddie Mac |
| `file_unchanged` | A file with this name was sent before, with other content | Section 4 |
| `file_completeness` | Lines, messages and Bronze rows are not equal | Were messages deleted in Kafka? Run the vintage again |
| `dq_loan_count` | The number of loans is not the expected one (`expected_loans` in `config/`) | Is it the right file? |
| `record_coverage`, `quarantine_rules`, `loss_integrity`, `missing_codes`, `forbearance_records` | Silver lost or changed something | An error in the code. Do not change a limit to get past it |
| `vantage_score_unused` | The sample now has VantageScores, a column that Silver leaves out (rule T-14) | The owner decides whether the column is needed |
| `dq_unemployment_*`, `dq_mortgage_rate_*` | A series is missing, there are double rows, or a value cannot be read | Look at the saved response or file. Ask BLS again with `--refresh-bls` |
| All checks of the layer `gold` | Totals, groups or keys do not fit together | An error in the code or in a SQL file |
| `dq_public_values` | A hidden value could be worked out from the public version | Neither version is exported. The message names the tables. [Decision log](decision-log.md) §5 explains when this happens although the data is right |
| "The check could not run", with the name of a function such as `loans_without_months` | For example too little memory. The check counts as failed | Remove the cause, then repeat the step with the same `--run-id`, and the steps after it |

A warning (`severity` = `warn`) does not stop a run. Read the warnings of the first run with real data and decide on the open questions in the [decision log](decision-log.md).

## 4. A source file has changed

`file_unchanged` means that the raw area has a file with the same name and release as an earlier run, but with other bytes.

1. Compare the size and the date with the earlier file. A damaged download is the most common reason: put the first file back.
2. If the new content is right, it is another delivery of the data. Bronze only adds new lines, so old and new lines must not be mixed. Load all files into an empty storage area. In `dev` and `ci`, set `CRP_AREA` to a new name.
3. In `prod` this means emptying the storage. That deletes data, so only the owner does it, after a backup.

## 5. Restore

The raw area is the source of truth. Bronze, Silver, Gold and the export can be built again from it at any time (DR-07).

1. Put the raw files back, for example with `python -m crp add-raw --from <folder with the downloaded files>`. The saved answers of the BLS API belong to the raw area too, in `raw/bls/unemployment/`. Without them the next run asks the API again.
2. Run the pipeline with all vintages.
3. Compare `KPI-02` in `ops.dq_result`: 0 differences to the last successful run with the same files. If the run records were lost too, compare the exported measures with the last export.

This was tested on made-up data: `tests/integration/test_run.py` keeps only the raw area, builds everything again in an empty place, and finds the same rows in every table and in the export. A restore on the server belongs to TSK-20 and has not been done.

## 6. The real sample on a laptop

The owner allowed this on 2027-01-01 ([decision log](decision-log.md), S8). It needs Docker, the seven files of the [README](../README.md#source-data) in one folder, and `.env` with two storage keys of your own and the BLS key. The first folder below holds these files and is only read. The second one is for the results.

```bash
export CRP_DRIVER_MEMORY=1g
alias crp-compose="docker compose -f compose.yaml -f compose.dev.yaml"
crp-compose build pipeline
crp-compose up --detach --wait kafka seaweedfs
crp-compose run --rm --volume "/path/to/the/files:/source:ro" pipeline python -m crp add-raw --env prod --from /source
crp-compose run --rm pipeline python -m crp run --env prod
crp-compose run --rm pipeline python -m crp verify --suite real --env prod
crp-compose run --rm --volume "/path/to/a/private/folder:/private" pipeline cp -r /srv/crp/export /private
crp-compose down
```

- `verify --suite real` counts the raw files again without Spark and compares them with the stored tables. It prints only "match" or "no match".
- The raw files, the tables and the messages stay in the volumes of Docker. `crp-compose down --volumes` deletes them.
- **The results are private, also the public version.** Nothing of them belongs into Git, an issue or a chat before the owner has approved the limits of the public version (decision log §5).

Measured on a laptop with 16 GB of memory, of which Docker had 7.8 GB: a complete run takes about 11 minutes, and the three containers stay within 4 GB. On the disk, Docker needed about 8 GB after five runs: 5 GB for the images, 3 GB for the files, the messages and the tables. The results are in [evidence](../evidence/real-sample.txt).
