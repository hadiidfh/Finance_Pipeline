# Decision log

Every decision that the documents left open, or where the build differs from them. The owner approves; until then the default is built.
Defaults live in `config/`, so most decisions change no code.

| Status | Meaning |
|---|---|
| Decided | The owner decided it |
| Default, waiting for owner | Built as described. The owner can still choose something else |
| Built, waiting for approval | A gap in the design was closed this way |

## 1. Settled by the owner (S1 to S6: 2026-12-31, S7 and S8: 2027-01-01)

| ID | Point | Decision |
|---|---|---|
| S1 | Sample or full dataset | Sample, 50,000 loans per vintage. Rules that were measured on the full dataset are applied as they are |
| S2 | Control totals | The totals in the data quality specification §9 belong to the full dataset. They are never compared with the sample |
| S3 | ASM-09, file layout | Closed for the full files: 31 and 35 fields on all lines. The same on all lines of the six sample files (Measured, 2027-01-01) |
| S4 | Unemployment source | BLS API. The FRED export of unemployment is only a cross-check |
| S5 | Imputed columns, outlier marks, completeness scores | Not in the MVP |
| S6 | TSK-20, server and deployment | Paused on 2026-12-31 until the core pipeline is reliable, reproducible and ready for GitHub. See [tsk-20-status.md](tsk-20-status.md) |
| S7 | Visibility of the GitHub repository | Public. The Technical Design had planned a private one. Two things follow. Every push is a publication, so the release review (CTL-05, TC-22) comes before it. And the self-hosted runner of ADR-11 must not serve this repository while it is public: a pull request from a stranger could run code on the server. TSK-20 needs a new decision about that |
| S8 | Real data on the laptop | Allowed for the real sample and for the BLS key, as long as the server is paused. It replaces the default of O7. Files, tables and exports stay in private folders and in the volumes of Docker. Published are only counts of lines and loans, times, memory and "match" or "no match" |

## 2. Open questions: the default is built

| ID | Question | Default in the build | Status |
|---|---|---|---|
| O1 | TR-05 stops the default curve at the last age that every loan could reach, but BRL-05 compares at age 60. A few loans of 2020 are too young for age 60 | The curve runs to the last observed age. `age_complete` and `loans_below_age` stand beside every value. The denominator stays all original loans | Default, waiting for owner |
| O2 | Loans that enter late (`LATE_ENTRY`): early defaults cannot be seen | They stay in numerator and denominator. `late_entry_loans` stands beside the curve | Default, waiting for owner |
| O3 | Status RA before any 90+ month or credit exit | BRL-01 exactly. The rows are counted as `RA_BEFORE_90` | Default, waiting for owner |
| O4 | ASM-05, parts of the loss | Tolerance $0.01, warning only | Default, waiting for owner |
| O5 | ASM-05, status jumps | Warning above 0.05% of the monthly steps of a vintage | Default, waiting for owner |
| O6 | KPI-05 asks for 100% matched months, but BLS published no value for October 2025 | Eligible are loan-months with a published value. The others are listed | Default, waiting for owner |
| O7 | Real data on the laptop | Only `tools/control_totals.py` and `tools/recalculate.py` read real files there: read-only, counts only | Settled: S8 |
| O8 | ASM-06, run-time limit | Proposed after the first full run on the server: 1.5 times the measured time | Default, waiting for owner |
| O9 | A FICO outside 300 to 850 or a DTI above 65 has no tag in the build specification | The value stays and the check `dq_value_ranges` counts it as a warning | Default, waiting for owner |
| O10 | The data quality specification named 12 lines of the real files, with what stands there. The terms of Freddie Mac allow research results in public, but no part of the dataset (BRL-07). One loss total (code 03, 2020) may come from fewer than 10 loans (BRL-18) | The findings and counts stay. The lines and this total are left out. The full version is only on the laptop of the owner, in `.local/docs/` | Default, waiting for owner |

## 3. Refinements of the Technical Design

| ID | Refinement | Status |
|---|---|---|
| R1 | Every `agg_` table has the long format: `measure` and `measure_type` belong to the key | Built, waiting for approval |
| R2 | Four delinquency rates: 30+ and 90+, each by loans and by balance | Built, waiting for approval |
| R3 | `ops.run_input` names every source file behind the measures of a run, with its checksum and the run that loaded it | Built, waiting for approval |
| R4 | The same file name with other content stops the run | Built, waiting for approval |
| R5 | `close-run` stores the final status and fails when a step failed or is missing | Built, waiting for approval |
| R6 | `SEGMENT_UNKNOWN`, `RA_BEFORE_90` and `CREDIT_EXIT_NOT_90` are counted in `ops.dq_result`, not stored as tags | Built, waiting for approval |
| R7 | One Python package, `src/crp/` | Built, waiting for approval |
| R8 | `loan_key` is `xxhash64(loan_id)`, with a blocking check for two loans with one key | Built, waiting for approval |

## 4. Decisions during the build

All of them are built and wait for approval.

**Run and safety**

| ID | Point | Decision and reason |
|---|---|---|
| D01 | Getting files into the raw area | `python -m crp add-raw --from <folder>` copies the downloaded files. It never replaces a file that has other content |
| D02 | Status in `ops.source_manifest` | `sending` before the first message of a file, `sent` for each month after Kafka confirmed it, `loaded` for economic files. An interrupted file is therefore known by its checksum too |
| D03 | Failed checks and single steps | A complete run stops at its first failed check. Three gates do the same for a step that is started alone and for `--mode measures-only`: Silver needs a complete Bronze, Gold needs a Silver that passed `check-silver` since it was last written, and an export needs a run without any failed blocking check |
| D04 | A step repeated in the same run | Its results are added again. The latest result counts, and the export holds only that one. A check that could not run is replaced as soon as it runs in the repeated step, with all vintages of the first attempt |
| D05 | KPIs | KPI-01 to KPI-05 are rows of `ops.dq_result` with layer `run` and kind `kpi`, so the report needs no extra table |
| D25 | Two complete runs in one area at the same time | The second one stops at once. The lock is held by the process, so nothing has to be removed after a crash. Single steps do not take it: Airflow allows one active run |
| D06 | A vintage that is in Silver but not in Gold | The dimensions leave it out, because no measure may show it with 0 loans |

**Data**

| ID | Point | Decision and reason |
|---|---|---|
| D07 | A field with a code for "not available" that is empty in the source | The value stays empty and the tag is set, but there is no reason, because the source gave none |
| D08 | Codes and states that are not in the published lists | The loan stays in every total, under "not in the user guide", "not in the list of states" or "not available" |
| D09 | More than one row with an exit code | The last one counts. The exit month is the exit date, or the report month if there is no date. If two of them have a loss, the check `unique_rows` stops the run, because one of the losses would be counted wrongly. On the full dataset no loan has a row after its exit (Measured) |
| D10 | A row after the exit (`ROW_AFTER_EXIT`) without an exit code | It counts as active in its own month, and the exit stays |
| D11 | A default at a loan age below 1 | It counts from age 1 in the curve |
| D12 | Missing parts of a loss | They count as 0 when the parts are compared with the loss |
| D13 | A loss without a balance at removal | Blocks the run (`loss_balance_known`), because the severity would be wrong |
| D14 | BLS | One saved answer is used for all later runs. `--refresh-bls` asks again. All requests must succeed before the first file is saved |

**Measures**

| ID | Point | Decision and reason |
|---|---|---|
| D15 | Economic values in `agg_state_month` | `measure_type` is `economic`. They have a value but no numerator and no denominator, because they do not come from loans |
| D16 | Groups and months without loans | They have a row with count 0 and an empty rate, so the report shows no gaps |
| D17 | Loans in forbearance before 2014 | Denominator 0 and an empty value. "0 loans" would be wrong, because the plan was not published |
| D18 | `is_late_entry` in `dim_loan` | An extra column, needed for O2 |
| D19 | Balance rates in the public version | They never show dollars. With them a reader could work out the balance of a few loans |
| D26 | `age_complete` | It looks at every loan of the vintage, as TR-05 says, also in the rows of a single segment. `loans_below_age` counts the loans of the row's own segment |
| D27 | A group of 10 loans in the made-up data | It was expected to be shown in the public curve. That was a mistake in the expected results: with only the two smaller groups hidden, their rates follow from the shown values. BRL-18 asks to hide another value then. The second calculation of `verify` found it |
| D31 | The first months of the public version | **Decided by the owner on 2027-01-01.** It starts with the first month in which 10 or more loans are active, all vintages together. In the sample this is January 2007, and December 2006 is left out (Measured). No loan can be 90 days late in its first month, so a reader would know that rate although it is hidden. The private version keeps every month. The proof counts the loans again and accepts no other missing month |

**Technology**

| ID | Point | Decision and reason |
|---|---|---|
| D20 | Versions | Python 3.12, Java 17, Spark 4.1.4, Delta Lake 4.3.1, Kafka 4.3.2, SeaweedFS 4.59. They are pinned in `constraints.txt`, `tools/jars.sha256` and the Docker files |
| D21 | Delta Lake through its JAR and SQL | The Python package `delta-spark` is not used: one source of truth for the version, and nothing is downloaded during a run |
| D22 | `spark.sql.legacy.parameterSubstitution.constantsOnly` | Switched on. The SQL parser of Delta 4.3.1 loses the named parameters of Spark 4.1, for example `:run_id` |
| D23 | `spark.sql.constraintPropagation.enabled` | Switched off. For the 35 parsed columns of Silver, Spark filled the memory before it read a row |
| D24 | `src/crp/gold/` | An extra folder that runs the files of `sql/gold/` |
| D28 | Memory of Java | The pipeline sets `MALLOC_ARENA_MAX=2` before Spark starts, and Spark remembers only its last queries. With `driver_memory` 1 GB, a complete run on made-up data then needs 1.9 GB instead of 3.0 GB (Simulated). The container on the laptop is limited to 2.5 GB |
| D29 | Retries in Airflow | None. The command repeats a connection error itself and never a failed check. Airflow cannot tell the two apart. One task runs at a time, because every task starts Spark |
| D30 | Download of the Java libraries | Maven Central refused a computer of GitHub with "Too Many Requests" on 2027-01-01. `tools/get_jars.py` now tries four times and takes turns between Maven Central and the copy of it that Google keeps. The pinned checksums decide whether a file is kept, so no server has to be trusted |
| D32 | Memory for the real sample | `CRP_DRIVER_MEMORY` changes the memory of Java for `--env prod`. With 1 GB, a complete run of the real sample took 11 minutes on a laptop and fits into the container of 2.5 GB. With 2 GB it took 11 minutes and up to 3.2 GB (Measured) |

## 5. Limits of the public version

The filter hides values from fewer than 10 loans and everything that would give them away through sums, also across tables. It does not protect against the following. The owner decides whether that is acceptable before a public release (BRL-07, BRL-18).

- Counts are always shown, as FR-18 asks. A vintage with fewer than 10 loans, or a small group in which every loan ended with a credit event, is therefore visible as a count.
- A reader who knows how the filter chooses can read a hidden total as "the rest is 0".
- The active balance of two neighbouring months can show the balance of one loan that entered in between.
- Beside the curve, `unresolved_defaults`, `late_entry_loans` and `loans_below_age` are empty in hidden rows, but they are not part of the proof. A reader can subtract the shown groups from the total and gets the sum of the hidden groups.
- What a reader knows from other sources is not part of the proof.

**The proof can stop both exports although the data is right.** If the counts, which are always public, give away the default rate of a very small group, hiding more values does not help. The run then ends with `dq_public_values`. In random made-up worlds with only 60 to 160 loans per vintage this happened in 477 of 1,500 cases (Simulated). With 50,000 loans per vintage only a tiny group is at risk, for example "Unknown". The owner then decides, for example to hide those counts too or to merge the group.
