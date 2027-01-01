# Credit Risk Analytic

A batch pipeline that turns the public loan files of Freddie Mac into measures of **delinquency, default and realized loss** for mortgages from 2007, 2015 and 2020: a crisis year, a normal year and a pandemic year.

It is a portfolio project for data engineering in finance. The focus is on numbers that can be trusted: every result leads back to its source files, every total is compared with its source, a second run changes nothing, and a failed run never replaces the last good result.

## Status

| Part | State |
|---|---|
| Pipeline from files to Parquet, all measures and checks | Works on **made-up data**, with and without Kafka and S3 storage |
| Results for real mortgages | **None yet.** The sample files of Freddie Mac have not been loaded |
| Server, deployment | Paused, see [docs/tsk-20-status.md](docs/tsk-20-status.md) |
| Power BI report | Not built. The [report guide](docs/report-guide.md) describes the pages |

No number that this repository produces today says anything about real mortgages.

## Scope

- **In:** 50,000 sampled loans for each of the three years, Release 48, data up to 30 June 2026. State unemployment (BLS) and the weekly mortgage rate (Freddie Mac through FRED) stand beside the delinquency.
- **Out:** probability of default, expected loss, machine learning, the full dataset, several releases, real-time processing.

The terms: a loan is *delinquent* when it is 30 or more days late. It *defaults* in the first month in which it is 90 or more days late, or when it ends with a credit event. *Severity* is the loss divided by the balance at the end of the loan. All definitions are in [requirements-and-scope.md](docs/requirements-and-scope.md) §5.3.

## Architecture

```mermaid
flowchart LR
    F[Loan files] --> C{check-files}
    C -->|31 / 35 fields| K[Kafka<br>month by month]
    K --> B[(Bronze<br>every line unchanged)]
    API[BLS API] --> B
    FRED[FRED file] --> B
    B --> S[(Silver<br>typed, tagged,<br>quarantine)]
    S --> G[(Gold<br>dimensions, facts,<br>measures)]
    G --> P[(Public tables<br>small values hidden)]
    G --> X[/Parquet, private/]
    P --> Y[/Parquet, public/]
    X --> R[Power BI]
    Y --> R
```

| Layer | What it does | Technology |
|---|---|---|
| Bronze | Stores every line as received. A line that is sent twice is stored once | Kafka, Spark Structured Streaming, Delta Lake |
| Silver | Converts types, replaces codes such as 9999 by an empty value with a reason, tags unusual rows, moves unusable rows to a quarantine | PySpark, Delta Lake |
| Gold | Holds all business rules: one default per loan, losses, segments, seven tables of measures | Spark SQL, one file per table in `sql/gold/` |
| Public | Hides every value from fewer than 10 loans, and everything that would give it away | PySpark and Spark SQL |
| `ops` | Records of every run: steps, checks, compared totals, files with checksums | Delta Lake |

After Bronze, Silver and Gold, blocking checks compare the layer with the one before. If one fails, the run stops and the last export stays.

## Requirements

- Linux, or Windows with WSL 2 (Ubuntu). The commands do not work in a Windows terminal, and the Windows drives are slow in WSL: clone the project into your Linux home folder.
- Python 3.12 (not newer) and Java 17
- About 2.5 GB of free memory and 2 GB of disk
- Only for Kafka and S3 storage: Docker with Compose. With Docker Desktop on Windows, switch on the WSL integration for your Linux first (Settings > Resources > WSL integration). Without it, `docker` has no connection inside WSL

## Install

```bash
git clone https://github.com/hadiidfh/Finance_Pipeline.git
cd Finance_Pipeline
python3.12 -m venv .venv
source .venv/bin/activate
pip install --constraint constraints.txt --editable ".[dev]"
python tools/get_jars.py --groups delta      # Delta Lake for Spark, about 9 MB
```

All Python versions are pinned in `constraints.txt`, and the Java libraries in `tools/jars.sha256` with their checksums.

On Ubuntu 24.04, `sudo apt install python3.12-venv openjdk-17-jre-headless` gives Python and Java. Newer systems have no Python 3.12. There, [uv](https://docs.astral.sh/uv/) brings it: write `uv venv --seed --python 3.12 .venv` instead of the third line above.

## Run it with made-up data

No key, no container and no download is needed.

```bash
python tools/make_fixture.py --out ~/made-up-data
python -m crp add-raw --env dev --source files --from ~/made-up-data
python -m crp run --env dev --source files
```

This takes about two and a half minutes. The last line says `"event": "run_finished"` and `"status": "succeeded"`. The made-up files hold about 570 loans, with 87 planted errors that the pipeline must find.

The same run through Kafka and S3 storage:

```bash
cp .env.example .env                         # then choose your own two storage keys in .env
set -a; source .env; set +a
python tools/get_jars.py                     # now all Java libraries, about 665 MB
docker compose -f compose.yaml -f compose.dev.yaml up --detach --wait
python -m crp add-raw --env dev --from ~/made-up-data
python -m crp run --env dev
docker compose -f compose.yaml -f compose.dev.yaml down
```

### The command

```text
python -m crp <step> --env dev|ci|prod [--vintage 2007 2015 2020] [--run-id ID] [--source kafka|files] [--mode full|measures-only]
```

| Command | Does |
|---|---|
| `run` | All 14 steps in order. `--mode measures-only` starts from Silver, for example after a change of a business rule |
| `check-files` ... `close-run` | One step. `python -m crp --help` lists them in order |
| `add-raw --from <folder>` | Copies source files into the storage area. It never replaces a file that has other content |
| `verify --suite fast` | Tests the pipeline from the outside, see below |

The exit code is 0 only when everything succeeded. The [runbook](docs/runbook.md) explains the others and what to do after a failure.

[dags/credit_risk_pipeline.py](dags/credit_risk_pipeline.py) holds the same 14 steps as a DAG for Apache Airflow 3.4, with manual start. It is tested without a server and has not run on one yet, because that belongs to the paused server task.

## What comes out

With `--env dev`, everything is below `~/.crp/dev/main/` (`CRP_HOME` and `CRP_AREA` change the place):

| Folder | Content |
|---|---|
| `storage/` | The Delta tables: `bronze/`, `silver/`, `gold/`, `ops/`, and the source files in `raw/` |
| `export/private/` | Parquet files for the owner: 7 tables of measures, 4 dimensions, the records of the run |
| `export/public/` | The same measures with small values hidden. No loan, no loan identifier |

Each table of measures has one row per group and measure, with numerator, denominator, number of loans behind the value, the value, a mark for fewer than 100 loans, and the run:

| Table | One row for each | Measures |
|---|---|---|
| `agg_delinquency_month` | vintage, month | Active loans and balance, 30+ and 90+ rate by loans and by balance, unknown status, acquired property |
| `agg_default_curve` | vintage, segment, loan age | Cumulative default rate |
| `agg_loss_segment` | vintage, segment, loss type | Total loss, average loss, severity, loans with and without a published loss |
| `agg_exit` | vintage, exit code | Loans that ended, and loans that have not |
| `agg_default_outcome` | vintage, year, outcome | What became of the defaults |
| `agg_forbearance_year` | vintage, year, forbearance group | Defaults and losses during and outside forbearance |
| `agg_state_month` | state, month | Delinquency beside unemployment and mortgage rate |

To look at a result:

```bash
python - <<'PY'
import pathlib
import pyarrow.parquet as pq

file = pathlib.Path("~/.crp/dev/main/export/private/agg_loss_segment.parquet").expanduser()
for row in pq.read_table(file).to_pylist():
    if row["segment_key"] == 0:  # all loans of the vintage
        print(row["vintage"], row["loss_type"], row["measure"], row["value"], "from", row["loans_behind"], "loans")
PY
```

## Configuration

| File | Holds |
|---|---|
| `config/dev.yaml`, `ci.yaml`, `prod.yaml` | Release, cut-off date, vintages, all limits and periods, places, memory. A test makes sure that the business values are the same in all three |
| `config/columns.yaml` | The layout of the loan files |
| `config/dq_rules.yaml` | The data quality rules and their limits |
| `config/state_fips.yaml`, `company_mapping.yaml`, `report_texts.yaml` | States, spellings of company names, texts of the report |
| `.env` | Keys only. It is made from `.env.example` and never committed |

No limit, date or path is written in code or SQL.

## Source data

The real files are **not** in this repository, and must never be: the terms of Freddie Mac do not allow passing them on.

| Source | How to get it | File |
|---|---|---|
| Single-Family Loan-Level Dataset, sample | Free registration at [Freddie Mac](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset). Download the samples for 2007, 2015 and 2020 of **Release 48** | `sample_orig_<year>.txt`, `sample_perf_<year>.txt`, without header, separated by <code>&#124;</code>, 31 and 35 fields |
| 30-year mortgage rate | [FRED, series MORTGAGE30US](https://fred.stlouisfed.org/series/MORTGAGE30US), weekly, as CSV | `weekly,_ending_thursday.csv` with the header `observation_date,MORTGAGE30US` |
| State unemployment | The step `fetch-bls` asks the BLS API once and saves the answer. It needs a [free key](https://data.bls.gov/registrationEngine/) in `BLS_API_KEY` | - |

Put the seven files into one folder and run `add-raw --from <folder>`. `check-files` rejects a file with a wrong layout, an empty file, and a file that has changed since an earlier run. The source folder is only read.

Real loan data belongs on the server only, and `--source files` is refused there. Two small tools read real files on their own, without Spark and without code of the pipeline, and print only counts: `tools/control_totals.py` and `tools/recalculate.py`.

## Tests

```bash
pytest -m "not containers"            # the tests that need no services
python -m crp verify --suite fast     # after every change
python -m crp verify --suite full     # with Kafka and S3 storage, before a pull request
pre-commit install                    # secret scan, privacy check and linters before every commit
```

`pytest` tests the rules with made-up rows: limits, planted errors, every blocking check with a mistake it must find, interrupted runs, and repeated runs. `verify` is a second opinion: it starts the real command on made-up data, reads the stored tables back and compares them with results that were calculated in another way. It reports PASS, FAIL, NOT BUILT or NOT RUN for each check. On Windows, `bash .claude/skills/verify-crp/verify.sh fast` starts it in WSL.

GitHub Actions runs the same checks for every pull request and every push to `main` ([ci.yml](.github/workflows/ci.yml)). It needs no key and no real data.

## Repository

```text
config/          settings, file layout, data quality rules
dags/            the same steps as tasks of Apache Airflow
sql/gold/        one SELECT per table: dimensions, facts, measures
sql/public/      the public version of the measures
src/crp/         the command and its steps: producer, bronze, silver, gold, checks, export, verify
tools/           made-up data, independent recalculation, privacy check, download of the Java libraries
tests/           unit, SQL rules, integration
docs/            requirements, design, decisions, runbook, report guide
evidence/        results of tests, without loan data
```

## Known limits and open points

- **No real data yet.** The rules follow the published layout and measurements on the full dataset. The first load of the real sample can still show surprises. The checks are made to stop the run in that case.
- **Run time and memory with 150,000 loans are unknown.** Only made-up data and one real quarter in a separate tool have been measured.
- **Open decisions of the owner** are in the [decision log](docs/decision-log.md) §2, for example how to treat loans that are too young for the comparison at age 60.
- **The public filter has limits.** They are listed in the [decision log](docs/decision-log.md) §5 and must be accepted before anything is published.
- **October 2025 has no unemployment rate,** because it was never published. Guam, Puerto Rico and the Virgin Islands have no series. The value stays empty.
- One broker, one machine, no schedule: the data is a fixed release.

## Documents

[Requirements and scope](docs/requirements-and-scope.md) · [Technical design](docs/technical-design.md) · [Build specification](docs/MVP_BUILD_PROMPT.md) · [Data quality specification](docs/data-quality-spec.md) · [Decision log](docs/decision-log.md) · [Traceability matrix](docs/traceability.md) · [Runbook](docs/runbook.md) · [Report guide](docs/report-guide.md) · [Hand checks](docs/hand-checks.md)

Data: Freddie Mac Single-Family Loan-Level Dataset; U.S. Bureau of Labor Statistics; Freddie Mac Primary Mortgage Market Survey through FRED. This project is not connected to or approved by any of them.
