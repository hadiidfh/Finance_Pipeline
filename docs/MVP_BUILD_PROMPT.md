# Build Prompt: Credit Risk Analytic MVP

**What this file is.** Part 1 holds the commands you paste into Claude Code, one at a time. Part 2 is the specification that those commands tell Claude to read. Save this file in the repository as `docs/MVP_BUILD_PROMPT.md`.

**What it is built from**

| Document | Role | Name in the repository |
|---|---|---|
| Business Requirements & Scope v1.1 | What and why: rules (BRL), requirements (FR, NFR), acceptance criteria (AC) | `docs/requirements-and-scope.docx` |
| Technical Design & Implementation v1.0 | How: components (CMP), tables, tasks (TSK), test cases (TC) | `docs/technical-design.docx` |
| Data quality specification with measured results | Which cleaning rules Silver needs, with evidence | `docs/data-quality-spec.md` |

**The scope decision this prompt follows (owner, 2026-12-31).** The MVP uses the **sample files: 50,000 loans for each of 2007, 2015 and 2020**. The cleaning rules were found on the full dataset and are applied unchanged to the sample. The full dataset is not loaded in the MVP.

---

# PART 1. COMMANDS TO PASTE

## Step 0. Prepare once (you do this by hand)

1. **Make sure the GitHub repository is private.** The design needs this: a self-hosted runner on a public repository lets strangers run code on your laptop (ADR-11).
2. **Settle the open change in `.gitignore`.** Git shows the whole file as changed, which looks like Windows line endings only. Commit it or discard it, so that you start clean.
3. **Work through WSL 2.** Open the repository in VS Code from WSL (`/mnt/b/Download/Data Engineering/Project 2/Project_2/Project 2_Workspace`). Install Docker, Python 3.12, Java 17 and `gh`, then run `gh auth login`. If Spark or Git is slow on `/mnt/b`, clone the repository to `~/projects/Finance_Pipeline` and work there.
4. **Replace the old `.venv`.** It uses Windows Python 3.13.1 and was created under a different path. The design asks for Python 3.12, and a Windows environment does not work in WSL.
5. **Copy the documents into `docs/`** under the names in the table above. `data-quality-spec.md` is your existing file `PROMPT_Data_Quality_PySpark.md`.
6. **Download the sample files** for 2007, 2015 and 2020, Release 48, from Freddie Mac (DEP-01). They are not in your dataset folder, which holds the full quarterly files. Keep them in a private folder **outside** the repository.
7. **Install the plugin** in Claude Code, then start a new session:

   ```text
   /plugin marketplace add cursor/plugins
   /plugin install pstack@cursor-plugins
   /pstack:setup-pstack
   ```

   If setup offers to create a verification skill, decline for now. Step 2 does it once there is something to run.

## Step 1. Foundation (TSK-01 and TSK-02)

The verification skill must launch and drive something real, and the repository is still empty. So a small working base comes first.

```text
/pstack:poteto-mode Read docs/MVP_BUILD_PROMPT.md Part 2 completely, then docs/requirements-and-scope.docx, docs/technical-design.docx and docs/data-quality-spec.md. Do TSK-01 and TSK-02 only: CLAUDE.md, repository layout, pinned versions, Docker Compose, settings, the `python -m crp` command, and the generator for made-up data. Done when every "Done when" item for TSK-01 and TSK-02 in Part 2 §15 passes. Do not start TSK-03. Do not open .env. Open one pull request and stop.
```

## Step 2. Create the automatic test tool (verification skill)

Paste the command together with the answer, so Claude does not have to guess:

```text
/pstack:create-verification-skill

This is a batch data pipeline. There is no web server, API endpoint or ledger. The "app" is the command `python -m crp`, and its result is the Delta tables, the ops tables and the Parquet export. Name the skill verify-crp.

Drive the real command on the made-up data, then read the stored tables back. Do not prove a change by calling internal functions. Verify all of these and show the evidence:

1. TESTS: ruff, sqlfluff and pytest pass.
2. PLANTED ERRORS: run the made-up data from file to export. Every planted error gets exactly the expected tag, quarantine reason or rejection. Every clean row gets [].
3. BALANCE (our version of debit = credit): for each file, lines in file = messages sent = Bronze rows, and Bronze rows = Silver rows + quarantined rows. Difference 0. Total Actual Loss by exit code is the same in the source, Silver and fact_loss. Difference $0.00.
4. IDEMPOTENCY: run the same files twice and send the same file twice. Row counts, table content (without run_id and loaded_at), measures and total loss are identical.
5. BUSINESS RULES: the worked examples in Part 2 §9.4 return exactly the documented values.
6. TRACE: every run_id in every gold.agg_ table leads to its source files in ops.
7. PUBLIC FILTER: 9 loans hidden, 10 shown; no hidden value can be derived; the private version is unchanged.
8. SAVED API RESPONSE: the BLS client makes one call, then reuses the saved file. Test with a stand-in, never with the real API.
9. PRIVACY: no key, no real loan ID and no source line in logs, tests, Git-tracked files or your replies.
10. CONTROL TOTALS: on the server with the real sample, PySpark equals tools/control_totals.py exactly.

Suites: "fast" = 1, 2, 3, 4, 5, 8, 9 without containers, after every code change. "full" = 1 to 9 with Kafka and SeaweedFS, before every pull request. "real" = 10, only on the server and only when I ask. Checks for parts not built yet must report NOT BUILT, never PASS.
```

## Step 3. Build one task at a time

Rule: **one task = one command = one branch = one pull request.** Start a new session for each command. Review the pull request and merge it yourself before you paste the next one.

**Phase 0. Foundations**

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-03 only: CI on pull requests with lint, secret scan and all tests on made-up data. Done when the TSK-03 items in §15 pass and one CI run on the pull request is green. Verify with the verify-crp skill, suite full.
```

**Phase 1. Thin slice: 2007 from file to report**

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-04 only: tools/control_totals.py and the layout check of the real files (§5). Read real files as read-only and print counts only, never a line. Done when the TSK-04 items in §15 pass. Verify with verify-crp, suite fast.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-05 only: validator, manifest and Kafka producer (§6). Done when the TSK-05 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-06 only: Bronze loader for the loan files (§6). Done when the TSK-06 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-07 only: Silver tables, transformation rules T-01 to T-15, tags and quarantine (§7). Done when the TSK-07 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-08 only: checks, reconciliation and run log (§8). Done when the TSK-08 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-09 only: dimensions, fact_loan_month and fact_default (§9). Done when the TSK-09 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-10 only: agg_delinquency_month and agg_default_curve (§9). Done when the TSK-10 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-12 only: private Parquet export and the build guide for the Portfolio page (§10, §13). Done when the TSK-12 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-20 only: server setup scripts, deployment, smoke test and rollback (§12). Write the scripts and the step-by-step guide. Do not connect to my server and do not deploy: I run those steps and paste the results. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-11 only: the Airflow DAG (§11). Done when the TSK-11 items in §15 pass. Verify with verify-crp, suite full.
```

**Phase 2. Full build: three vintages, all measures**

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-13 only: configuration and guide to load 2015 and 2020, and the limits from §3. I run the load on the server and paste counts. Compare them with the control totals and report every difference. Done when the TSK-13 items in §15 pass.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-14 only: fact_loss, fact_exit, agg_loss_segment and agg_exit (§9). Done when the TSK-14 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-15 only: agg_forbearance_year and agg_default_outcome (§9). Done when the TSK-15 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-16 only: BLS client, economic tables and agg_state_month (§6.4, §7, §9). Test the BLS client with a stand-in only. Done when the TSK-16 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-17 only: low-observations mark on all measures, public filter and both exports (§10). Done when the TSK-17 items in §15 pass. Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-18 only: build guide and checklists for all six Power BI pages (§13). I build the pages; you check the numbers I paste against the export. Verify with verify-crp, suite fast.
```

**Phase 3. Proof and release**

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-19 only: independent recalculation tool, the form for 20 hand-checked defaults and the form for five traced figures (§14.3). I do the hand checks. Never fill in a result for me. Verify with verify-crp, suite fast.
```

```text
/pstack:poteto-mode Follow docs/MVP_BUILD_PROMPT.md Part 2. Do TSK-21 only: restore guide, runbook, README, evidence index and updated traceability matrix. Mark a requirement as Tested only if evidence exists. List everything that is still open. Verify with verify-crp, suite full.
```

## Step 4. Every later feature or bug fix

Never ask for code directly. Start with `/pstack:poteto-mode`, name **one result**, and give **a check that can pass or fail**:

```text
/pstack:poteto-mode [one result]. Rule: [BRL, FR or T number]. Follow docs/MVP_BUILD_PROMPT.md Part 2. Add tests for [normal case] and [boundary or error case]. Done when [check]. Verify with verify-crp, suite full.
```

The transfer-limit example from your notes, translated to this project (a rule with a limit, a safe write and a boundary test):

```text
/pstack:poteto-mode Change the low-observations limit from 100 to 50 loans. Rule: BRL-10, new Requirements version 1.2. Change config only, not SQL. The gold tables must be replaced in one step, so a failed run leaves the old version readable. Add tests for 49 loans (marked) and 50 loans (not marked). Verify with verify-crp, suite full.
```

```text
/pstack:poteto-mode Fix: a second run of load_bronze for 2007 adds rows. Write a failing test first, find the root cause, then fix it. Done when two loads give the same row count and content. Verify with verify-crp, suite full.
```

When commands, folders, tables or checks change, run `/pstack:maintain-verification-skill` so the test tool stays correct. Do this at least at the end of every phase.

## What only you can do

| When | Your action |
|---|---|
| Before TSK-04 | Download the sample files; confirm they are Release 48 |
| Every pull request | Review after a pause, then merge |
| TSK-13 | Decide on the open points in Part 2 §3.2 |
| TSK-16 | Request the BLS key and type it into the key file on the server. Never paste it into the chat |
| TSK-20 | Create the virtual machine, run the setup scripts, register the runner, start deployments |
| TSK-11 | Start the first real run of 2007 on the server and paste the counts |
| TSK-12, TSK-18 | Build and refresh the Power BI pages |
| TSK-19 | Check 20 defaults and trace five figures by hand |
| Release | Review the public version against BRL-07 and BRL-18, read the current Freddie Mac terms, accept the MVP |

---

# PART 2. SPECIFICATION

## 1. Role and mission

You are a senior data engineer. You build the Credit Risk Analytic MVP with one owner, who decides everything. The product measures delinquency, default and realized loss of Freddie Mac mortgages for the 2007, 2015 and 2020 vintages. It is a batch pipeline:

```text
files -> check -> Kafka (month by month) -> Bronze -> Silver (PySpark) -> Gold (Spark SQL) -> public filter -> Parquet -> Power BI
                                            BLS API and FRED file -> Bronze       every step: checks + run log in ops
```

The MVP is finished when every Must requirement in the BRD has a passing test case with stored evidence, and the owner has accepted it.

**Out of scope.** Do not build any of these: PD, LGD, EAD, expected loss, machine learning, several releases, incremental loads, the full dataset, real-time processing, an API, an AWS deployment, imputed values.

## 2. Working rules

### 2.1 Which document wins

1. This file, for the points in §3 and wherever it says "Refinement".
2. The BRD, for business meaning: BRL, FR, AC, scope.
3. The Technical Design, for structure: CMP, tables, tasks, TC.
4. `docs/data-quality-spec.md`, for cleaning rules and tags. Its Part 1, folder structure, phases, metrics and imputation belong to a separate assignment. Do not build those here.

If two sources conflict and §3 does not settle it, stop and ask. Never change a rule, a limit or an expected value to make a test pass.

### 2.2 Method

- Every code change runs in `/pstack:poteto-mode`. If the owner asks for code without it, say so in one line and work as if it were on.
- Work on one TSK at a time, on a branch such as `feature/TSK-07-silver`. Commit messages and pull requests name the TSK and requirement IDs.
- Write the test for a business rule before its SQL.
- A task is finished only after you ran `verify-crp` yourself and showed the results. If a check failed or did not run, say that first.
- You may commit, push your own branch and open the pull request. Never merge, tag, deploy, force-push or delete data. The owner does that.
- Stop and report if the same check fails three times, a source contradicts the data, or a step needs a key or a decision.

### 2.3 Honesty

- Never invent a number. Mark each reported value as **Measured** (real data), **Simulated** (made-up data) or **Assumed**.
- "0 found" is a valid result. "Not run" is a valid status.
- Results on made-up data prove that the logic works. They say nothing about mortgages.

### 2.4 Privacy (NFR-03, BRL-07)

- Never print, log, commit or quote a real loan line, a real loan ID or a key. Everything you print in a session leaves the laptop. Report counts, file names and line numbers only.
- Do not open `.env` or the key file. Read keys in code from the environment only.
- A total that comes from fewer than 10 loans can reveal a single loan. Keep it out of Git too.
- Made-up loan IDs use sequence numbers from 9900000 upward, for example `F07Q19900001`. The privacy check treats any other ID-shaped text in Git, logs or evidence as a failure.
- Source folders are read-only.

## 3. Decisions

### 3.1 Settled

| ID | Point | Decision |
|---|---|---|
| S1 | Sample or full dataset | Sample, 50,000 loans per vintage. The BRD does not change. Rules measured on the full dataset are applied as they are |
| S2 | Control totals | The totals in the data quality specification §9 belong to the full dataset. **Never compare the sample with them.** Sample totals come from `tools/control_totals.py` (§5.3) |
| S3 | ASM-09 | Closed for the full files: 31 and 35 fields on all lines. Check again on the sample files |
| S4 | Unemployment source | BLS API. The FRED unemployment export in the dataset folder may be used only as a cross-check |
| S5 | `_imputed` columns, IQR outliers, completeness scores | Not in the MVP. No requirement uses them, and imputed values must never reach a risk measure |

### 3.2 Open: build the default, let the owner decide

Record each one in `docs/decision-log.md` with status "Default, waiting for owner". Defaults live in config, so a decision changes no code.

| ID | Question | Why it matters | Default |
|---|---|---|---|
| O1 | TR-05 stops the default curve at the last age that **every** loan could reach. BRL-05 compares at age 60 | On the full data, 347 loans of the 2020 vintage have a first payment in 2022 or later. By June 2026 they are at most 54 months old. About 4 such loans are expected in the sample, and one is enough to stop the 2020 curve before 60 and fail AC-02. TC-02 asks for both things at once | Calculate the curve up to the last observed age. Store `age_complete` (true while every loan could reach that age) and `loans_below_age`. Show age 60 with that count beside it. The denominator stays all original loans (BRL-15) |
| O2 | Loans that enter late (`LATE_ENTRY`) | Their early defaults cannot be seen. Full data: 7,254 / 41,473 / 0 loans | Keep them in numerator and denominator. Show their number beside the curve |
| O3 | RA before any 90+ row or credit exit (`RA_BEFORE_90`) | The default month may be recorded late. Full data: 371 / 73 / 0 rows | Follow BRL-01 exactly. Count and report them |
| O4 | ASM-05, loss components | Difference was $0.00 on all 106,355 full-data rows with a loss | Tolerance $0.01, warning only |
| O5 | ASM-05, status jumps | 0.0457% / 0.0055% / 0.0033% of monthly steps in the full data | Warn above 0.05% per vintage |
| O6 | KPI-05 asks for 100% matched months, but October 2025 has no unemployment value | The target could never be met | Eligible = loan-months for which BLS published a value. List the others: October 2025, and GU, PR, VI |
| O7 | Real data only on the server (Technical Design §2) | `tools/control_totals.py` must read the real files once | Allow it on the laptop: read-only, private folder, counts only. The pipeline itself reads real data only on the server |
| O8 | ASM-06, run-time limit | Unknown until the first full run | After that run, propose 1.5 times the measured time |

### 3.3 Refinements of the Technical Design

These close gaps found while combining the three documents. Build them, and add each to the decision log for the owner to approve.

| ID | Gap | Refinement |
|---|---|---|
| R1 | `agg_` tables have one numerator, denominator and value, but several measures per row | Long format: add `measure` and `measure_type` (`count`, `total`, `rate`, `average`, `severity`) to every `agg_` key |
| R2 | The example SQL calculates delinquency by loans only. BR-01 and AC-01 also ask for balance | Four rates: 30+ and 90+, each by loans and by balance (Appendix B) |
| R3 | Bronze inserts new keys only, and Gold can be rebuilt for one vintage. A later run then uses rows loaded by an earlier run, and its `run_id` would not lead to those files (AC-20) | Add `ops.run_input`: for each run and vintage, the source file, checksum and the run that loaded it. Write it for **every** vintage used, also reused ones |
| R4 | A resent file with the same line numbers but different content would be silently ignored | Compare the checksum with the manifest. Same file name and release with another checksum: block |
| R5 | Airflow judges a run by its last tasks. `close_run` always runs, so a failed run could end green | `close_run` records the final status, then fails itself if any task failed |
| R6 | `SEGMENT_UNKNOWN`, `RA_BEFORE_90` and `CREDIT_EXIT_NOT_90` depend on business rules, which belong in Gold (ADR-04) | Count them in `ops.dq_result`. Do not store them as Silver tags |
| R7 | `src/producer`, `src/checks` and so on are very general import names | Use one package, `src/crp/`, with the same folders inside |
| R8 | `loan_key` must not change when another vintage is loaded | `xxhash64(loan_id)`, with a blocking check for two loans with the same key |

## 4. Stack, environments, repository

### 4.1 Versions

Python 3.12, Java 17, Spark 4.1.x, Delta Lake 4.3.x, Kafka 4.x (one broker), SeaweedFS, Airflow 3.4.x, Ubuntu Server LTS, Docker Compose. Pin exact versions in TSK-01 only after they ran together. Check these in the official documentation instead of relying on memory:

- The Delta artifact name includes the Spark version since Delta 4.1, for example `delta-spark_4.1_2.13`.
- `hadoop-aws` must match the Hadoop version inside the Spark build.
- Put all JAR files into the image at build time. A run must not download anything.
- Airflow and PySpark can need conflicting Python packages. Give the pipeline its own environment inside the image, and let Airflow start it as a command.

If Spark, Delta and SeaweedFS cannot work together, stop and show the error. ADR-03 names the fallback, a plain folder. The owner decides.

### 4.2 Environments

| Environment | Data | Limits |
|---|---|---|
| `dev`, WSL 2 | Made-up only | 4 GB in total; start only the services a test needs; no Airflow |
| `ci`, GitHub runner | Made-up only | 8 GB |
| `prod`, virtual machine | Real sample; made-up data for smoke tests in a separate storage area | 10 to 11 GB, about 80 GB disk |

Dev and CI can run without containers: storage as a local folder, and `--source files` in place of Kafka, with the same message format. `--source files` must be refused in `prod`.

### 4.3 Repository

Keep the existing repository and its history. `main.py` is empty: remove it.

```text
Finance_Pipeline/
├── CLAUDE.md                  # Appendix A
├── README.md
├── compose.yaml  compose.dev.yaml  compose.prod.yaml  Dockerfile
├── pyproject.toml  .env.example  .gitignore  .gitattributes  .pre-commit-config.yaml
├── .claude/skills/verify-crp/ # created in Step 2
├── .github/workflows/         # ci.yml, release.yml, deploy.yml
├── config/                    # dev.yaml, ci.yaml, prod.yaml, columns.yaml, dq_rules.yaml,
│                              # state_fips.yaml, company_mapping.yaml
├── src/crp/                   # cli, producer/, bronze/, silver/, checks/, export/, common/
├── sql/gold/  sql/public/     # one file per table
├── dags/  infra/
├── tools/                     # control_totals.py, recalculate.py, make_fixture.py
├── tests/unit/  tests/sql/  tests/integration/  tests/data/
├── docs/                      # the four documents, decision-log.md, runbook.md, report-guide.md, diagrams/
└── evidence/                  # counts and results, never loan-level data
```

- The current `.gitignore` blocks all `*.csv`, `*.json`, `*.parquet` and `*.xlsx`. Keep that as protection. Configuration is YAML for this reason. Allow single files by name only if a tool requires JSON.
- `.gitattributes` sets LF line endings, so scripts work in Linux containers.
- Convert the two `.docx` files to Markdown copies in `docs/` in TSK-01, so later sessions can read them quickly. The `.docx` files stay the originals.

### 4.4 Command

One command for people, tests, Airflow and the verification skill:

```text
python -m crp <task> --env dev|ci|prod [--vintage 2007 ...] [--run-id ID] [--source kafka|files]
tasks: check-files  produce  load-bronze  fetch-bls  load-economic  build-silver  check-silver
       build-dimensions  build-facts  build-measures  check-gold  build-public  export  close-run
       run      all tasks in order: --mode full | measures-only
       verify   suites: fast | full | real
```

Exit code 0 only on success. Without `--run-id`, the command creates one and prints it. Settings come from one YAML file per environment: paths, topics, memory, vintages, release, cut-off (2026-06-30), limits (100, 10, $0.01, 0.05%), COVID-19 period (2020-03 to 2023-10), forbearance start (2014-01). None of these may be written in code or SQL. Pass them to SQL as named parameters.

## 5. Source data

### 5.1 Files

| Source | Content | Notes |
|---|---|---|
| Six sample files | Origination and performance for 2007, 2015, 2020 | Pipe-delimited, no header, no quotes. File names come from config; read the real names in TSK-04 |
| BLS API | State unemployment, seasonally adjusted, 51 series | §6.4 |
| FRED CSV `mortgage30us` | Weekly 30-year rate | Already downloaded as a file. No API (CON-03) |

**Origination, 31 columns in this order:**
`fico, first_payment_date, first_time_homebuyer, maturity_date, msa, mi_pct, units, occupancy, cltv, dti, orig_upb, ltv, orig_rate, channel, prepay_penalty, amortization_type, state, property_type, postal_code, loan_id, loan_purpose, orig_term, num_borrowers, seller_name, super_conforming, pre_harp_loan_id, special_program, harp_indicator, valuation_method, interest_only, vantage_score`

**Performance, 35 columns in this order:**
`loan_id, report_month, current_upb, status_code, source_loan_age, remaining_months, defect_settlement_date, modification_flag, exit_code, exit_date, current_rate, non_interest_upb, last_paid_due_date, mi_recoveries, net_sales_proceeds, non_mi_recoveries, total_expenses, legal_costs, maintenance_costs, taxes_insurance, misc_expenses, actual_loss, cum_mod_cost, step_rate_flag, payment_deferral_flag, eltv, removal_upb, accrued_interest, disaster_flag, assistance_plan, current_mod_cost, interest_bearing_upb, mi_cancel_flag, servicer_name, cramdown_cost`

### 5.2 What to expect in the sample

Full-data counts scaled to 50,000 loans. **Assumed, for orientation only. Never use these as test values.** A result far outside them is a reason to look, not to fail.

| Per vintage | 2007 | 2015 | 2020 |
|---|---|---|---|
| Performance rows | about 3.0 million | about 3.5 million | about 2.7 million |
| Loans meeting BRL-01 | about 8,200 | about 2,000 | about 960 |
| Exits with code 02, 03 or 09 | about 4,300 | **about 98** | **about 13** |
| Exits with code 15 | about 220 | about 21 | about 4 |
| DTI missing / not applicable (HARP) | 1,170 / 0 | 2 / 4,120 | 2 / 0 |
| Status jumps | about 1,340 | about 190 | about 90 |
| Impossible monthly rates | about 8 | 0 | 0 |
| Loans in GU, PR or VI | about 230 | about 23 | about 13 |

**Consequence:** loss results for 2015 will be near or below the 100-loan mark even for the whole vintage. For 2020, almost every loss result will be hidden in the public version. This is correct behavior (BRL-10, BRL-18, RSK-01). State it on the Loss page and do not "fix" it.

Rare problems from the full data may not appear in the sample at all. Their rules stay, and the made-up data proves them.

### 5.3 Independent control totals: `tools/control_totals.py`

A small program that uses only the Python standard library, shares no code with `src/crp`, and streams a file line by line. It counts, per file: lines, field counts, distinct loans, rows with an Actual Loss, total loss by exit code (use `Decimal`), loans by exit code, status steps compared, `STATUS_JUMP`, `MONTH_GAP`, `UPB_ZERO_ACTIVE`, `RATE_INVALID`, rows with plan F, every placeholder code and the loans meeting BRL-01.

**Prove the tool before you trust it.** Run it on the full file for 2007Q1, where the answers are known:

| Check, full 2007Q1 | Must return |
|---|---|
| Origination rows = distinct loans | 302,331 |
| Performance rows | 19,455,523 |
| Rows with an Actual Loss | 24,436 |
| Status steps compared | 19,033,453 |
| STATUS_JUMP / MONTH_GAP | 7,049 / 199 |
| UPB_ZERO_ACTIVE / RATE_INVALID (performance) | 3 / 29 |
| Rows with plan F | 26,301 |
| Loans meeting BRL-01 | 47,461 |

Read the nested zip as a stream; do not unpack it. Then run the tool on the six sample files. Save the result in the private area, not in Git, because some totals come from fewer than 10 loans. In `evidence/`, store only "match" or "no match" for each check.

Do not assume that the rows of one loan stand together or in month order in the sample files. That was measured on the quarterly files only.

## 6. Ingestion: CMP-01 to CMP-03

### 6.1 Check and produce

1. Calculate checksum and line count. Check the field count of **every** line before anything is sent. Split so that empty fields at the end are kept. Any difference rejects the whole file.
2. Write `ops.source_manifest`: run, file, checksum, reporting month, lines, messages sent.
3. Send origination first, then performance grouped by reporting month, oldest first. Do not load a performance file into memory; use a first pass that records line positions by month.
4. Message, version 1: `key, raw_line, source_file, line_no, release, vintage, run_id`. The key is made of release, vintage, file type and line number. Wait for broker confirmation, then store the sent counts.

### 6.2 Bronze

- Structured Streaming with the `availableNow` trigger. Keep the checkpoint on a local volume, not in S3 storage.
- Insert only keys that are not in the table. **Remove duplicate keys inside each batch first.** A merge that only inserts writes both copies when one batch contains the same new key twice.
- If Kafka data was lost: delete the topics and the checkpoint, resend, and rely on the insert rule.
- Rows in Bronze must equal lines in the file and messages in the manifest. Otherwise stop.

### 6.3 Rules for all writes

- One Spark driver writes at a time (TR-10).
- Silver and Gold facts: replace the selected vintages in one Delta commit. Dimensions and measures: replace the whole table in one commit.
- Money is `decimal`, never `double`. No `collect()`, `toPandas()` or Python UDF on performance data.

### 6.4 Economic data

**BLS.** `POST https://api.bls.gov/publicAPI/v2/timeseries/data/` for 2007 to 2026. Series ID: `LASST` + two-digit state FIPS code + `0000000000003`. 51 series need two requests. Read the key from `BLS_API_KEY`.

- Call only if no saved response exists or the owner passes `--refresh-bls`. Save the response unchanged, with its retrieval time and without the key.
- Try three times with growing waits. The API can answer HTTP 200 with an error inside, so check its status field.
- Treat an empty value or `-` as missing. List gaps, never fill them. Extreme values in 2020 are real.

**FRED file.** On the file already profiled: 1,017 weeks from 2007-01-04 to 2026-06-25, no empty value, no duplicate date, values from 2.65 to 7.79. Accept dates that are not a Thursday.

## 7. Silver: CMP-04

Silver types, cleans, tags and quarantines. It applies no business rule (ADR-04).

### 7.1 Types and pitfalls

- Dates: `YYYYMM` to the first day of the month. Money: `decimal(14,2)`. Rates: `decimal(6,3)`. `remaining_months`: signed integer. Codes stay text: `01`, never `1`.
- Spark 4 stops a job when a normal `cast` fails. Turn empty text into null first, then use `try_cast` and `try_to_timestamp`. If text was present and the result is null, the conversion failed.
- Every row keeps `source_file, line_no, release, vintage, loaded_at, run_id`.

### 7.2 Transformation rules (basis: data quality results)

| ID | Problem in the data | Transformation |
|---|---|---|
| T-01 | No header | Name columns by position from `columns.yaml` |
| T-02 | Everything is text | Types as in §7.1 |
| T-03 | Placeholder codes look like values | Null plus `<column>_missing_reason = not_available`, only for: `fico` 9999; `mi_pct, cltv, dti, ltv, eltv` 999; `units, property_type, num_borrowers` 99; `first_time_homebuyer, occupancy, channel, loan_purpose` 9; `postal_code` 000 |
| T-04 | HARP loans have no DTI | DTI 999 with `harp_indicator = Y`: null, reason `not_applicable_harp` |
| T-05 | Status mixes numbers and codes | Keep `status_code`. Add `months_delinquent`; null for RA and XX |
| T-06 | Source loan age restarts after a modification | Keep as `source_loan_age`, never use it in a measure. Add `loan_age_calc` = months from first payment to reporting month + 1 (TR-04) |
| T-07 | Actual Loss is empty on some credit exits | Keep null, never 0. `loss_missing_reason`: `defect_settled` (a settlement date exists), `near_cutoff` (exit in April to June 2026), otherwise `unexplained` |
| T-08 | Recoveries and some expenses are negative | Keep every sign as published |
| T-09 | Assistance plan is empty before January 2014 | `plan_available = false` before 2014 |
| T-10 | Balances are rounded to $1,000 at source age 6 or less | Keep the value. Add `upb_is_rounded` |
| T-11 | Impossible interest rates: 0, or above 12% | Cleaned rate null with reason `out_of_range`. Keep the raw value in `<column>_raw`. Do not guess a correction |
| T-12 | Company names vary | Add `seller_group` and `servicer_group` from `company_mapping.yaml`. Without an entry, the group equals the original name. Never merge by similarity |
| T-13 | MSA is empty | Null with reason `not_msa_or_unknown` |
| T-14 | VantageScore was 9999 for every loan | Leave it out. If the sample holds another value, stop and report |
| T-15 | Keys can be missing, repeated or orphaned | Quarantine (§7.3), even though the full data had none |
| T-16 | GU, PR, VI and October 2025 have no unemployment value | Handled in Gold: left join, null, shown as "not available" |
| T-17 | The mortgage rate is weekly | Silver keeps weeks. Gold averages by calendar month |

**Never:** replace a missing loss with 0, remove outliers, correct a status jump, fill a missing month, interpolate unemployment, change a sign.

For each run and rule, store the number of changed rows in `ops.dq_result`. The number of rows with a missing reason must equal the number of source codes (AC-13).

### 7.3 Quarantine, in this order

1. Missing `loan_id` or `report_month`.
2. A value that cannot be converted.
3. Duplicates by key. Identical lines: keep one, quarantine the copies. Different lines: quarantine all.
4. Performance rows without a clean origination row. This includes rows of a loan quarantined in steps 1 to 3.

`silver.quarantine` stores `record_key, rule_id, reason, vintage, source_file, line_no, run_id` and the raw line (private). If one record breaks several rules, store one row per rule, but **count the record once** in the balance: Bronze rows = Silver rows + distinct quarantined records.

### 7.4 Tags

Keep the rules as data in `config/dq_rules.yaml`: `rule_id, tag, table, severity, action, limit, reference`. Conditions are in the data quality specification §6. Add to both Silver loan tables `error_tags` (array, `[]` when clean, never null, ordered by rule ID) and `max_severity` (`ERROR`, `WARN`, `INFO`, `NONE`). A condition that returns null counts as "not violated". **A tag never removes a row; only the quarantine rules do.**

| Rule IDs | Tags | Severity | What happens |
|---|---|---|---|
| SCH-01 | LAYOUT_MISMATCH | ERROR | Reject file |
| SCH-02, SCH-03, SCH-04 | MISSING_KEY, INVALID_NUMBER, INVALID_DATE, DUPLICATE_LOAN, DUPLICATE_LOAN_MONTH | ERROR | Quarantine |
| BUS-02 | ORPHAN_PERFORMANCE | ERROR | Quarantine |
| SCH-07 | table check | Block | Exactly 50,000 distinct loans per vintage |
| SCH-05 | INVALID_LOAN_ID | ERROR | Tag. Format and year only |
| SCH-06 | ID_QUARTER_MISMATCH | — | **Not used.** A sample file holds a whole year, so there is no file quarter to compare |
| VAL-01, 02, 03 | FICO_MISSING, DTI_MISSING, DTI_NOT_APPLICABLE, LTV_MISSING, CLTV_MISSING | INFO | Tag |
| VAL-04, 05, 06, 07 | LTV_OUT_OF_RANGE, RATE_INVALID, UPB_NEGATIVE, UPB_ZERO_ACTIVE, STATUS_NOT_LISTED | ERROR | Tag |
| VAL-08 | LOSS_SIGN_UNUSUAL | WARN | Tag |
| CAT-01, CAT-02 | EXIT_CODE_NOT_LISTED, CATEGORY_MISMATCH | ERROR | Tag |
| CAT-03, CAT-05 | STATE_NO_SERIES, NAME_VARIANT | INFO | Tag |
| CAT-04 | PLAN_BEFORE_2014 | WARN | Tag |
| CRS-01, 02, 03 | TERM_DATE_MISMATCH, CLTV_BELOW_LTV, UPB_PARTS_MISMATCH | ERROR | Tag |
| CRS-04, 06, 07 | LOSS_WRONG_CODE, LOSS_PARTS_MISMATCH, EXIT_DATE_DIFF | WARN | Tag |
| CRS-05 | LOSS_MISSING_EXPLAINED / LOSS_MISSING_UNEXPLAINED | INFO / ERROR | Tag |
| BUS-01, 03, 04, 05, 10 | STATUS_JUMP, ROW_AFTER_EXIT, MONTH_GAP, LATE_ENTRY, MI_EXPECTED | WARN | Tag |
| BUS-06 | SOURCE_AGE_RESTARTED | INFO | Tag, first row per loan |
| BUS-07, 08, 09 | SEGMENT_UNKNOWN, RA_BEFORE_90, CREDIT_EXIT_NOT_90 | INFO / WARN / WARN | Count in ops only (R6) |

Calculate rules that compare rows (jump, gap, row after exit) after duplicates are removed. `STATUS_JUMP` compares consecutive months only, and numbers only.

## 8. Checks and run records: CMP-06

Function `run_checks(layer, run_id)`. A check that cannot run counts as failed.

| Check or control | Rule | On failure |
|---|---|---|
| `dq_field_count`, CTL-04 | Every line has 31 or 35 fields | Block |
| File completeness, CTL-01 | Lines = messages = Bronze rows | Block |
| `dq_loan_count` | 50,000 distinct loans per vintage (from config; the made-up data has its own number) | Block |
| Record coverage, CTL-02 | Bronze = Silver + distinct quarantined records | Block |
| `dq_key_present`, `dq_unique_records`, `dq_has_origination` | Every failing record is quarantined and counted | Block if not |
| Loss integrity, CTL-03 | Actual Loss by exit code: Bronze = Silver + quarantined, and Silver = `fact_loss`. $0.00 | Block |
| Group totals | Six segments + Unknown = All | Block |
| Default totals | Three forbearance groups = all outcomes = all defaults | Block |
| `loan_key` is unique | R8 | Block |
| `dq_loss_code`, `dq_exit_last`, `dq_status_step`, `dq_loss_parts`, `dq_known_codes` | Data quality rules CRS-04, BUS-03, BUS-01, CRS-06, CAT-01/02 with VAL-07 | Warn |

Tables: `ops.run_log`, `ops.source_manifest`, `ops.run_input` (R3), `ops.dq_result`, `ops.reconciliation_result`. Rows are added, never changed. Each task writes one JSON log line at start and end: run, task, vintage, rows in, rows out, duration, status, error. Remove source lines and loan IDs from error texts before they are logged.

KPI-01 to KPI-05 are calculated from these tables. KPI-01 = critical checks passed ÷ all critical checks. A quarantine check passes when every failing record is quarantined and counted.

## 9. Gold: CMP-05

One Spark SQL file per table. Each starts with a comment that names its grain and its BRL.

### 9.1 Dimensions and facts

| Table | Grain | Content |
|---|---|---|
| `dim_segment` | Segment | Six groups (BRL-08), Unknown, All |
| `dim_month` | Month | Year, `in_covid_policy_period` (BRL-12) |
| `dim_state` | State or territory | Code, name, `has_unemployment_series` |
| `dim_exit_code` | Exit code | 01, 02, 03, 09, 15, 16, 96, "not ended" |
| `dim_loan` | Loan | Key, vintage, segment, state, first payment month |
| `fact_loan_month` | Loan and month | Status, `months_delinquent`, `loan_age_calc`, balance, plan, `plan_available`, exit code |
| `fact_default` | Defaulted loan | Month, year, age, forbearance group, outcome, `led_to_loss` |
| `fact_loss` | Loan with a loss value and code 02, 03, 09 or 15 | `loss_type` `main` or `code 15`, loss, balance at removal, loss month |
| `fact_exit` | Loan | Last exit code or "not ended" |
| `fact_state_economy_month` | State and month | Unemployment, average mortgage rate |

### 9.2 Business rules in short (full text: BRD §5.3)

| BRL | Rule |
|---|---|
| 01, 09 | Default = first month with `months_delinquent >= 3` or exit code 02, 03, 09. At most one per loan. Forbearance alone is not a default, but does not prevent one |
| 02, 14 | 30+ is status 1 or more, 90+ is status 3 or more. Active = record without an exit code. Rates divide by active loans **without** XX and RA; both are shown as separate numbers |
| 03, 04, 17 | Main loss = codes 02, 03, 09 with a loss value. Code 15 goes on a separate line. Average = loss ÷ loans. Severity = loss ÷ balance at removal. Only loans with a loss value. "Led to a loss" means above zero; the net total includes zero and negative values |
| 05, 15 | Curve = loans defaulted up to an age ÷ all original loans in the group. Compare at age 60 |
| 08 | LTV up to 80: (1) FICO below 680, (2) 680 to 739, (3) 740 and above. LTV above 80: (4), (5), (6) in the same order. FICO or LTV missing: Unknown |
| 10 | Rate, average or severity with fewer than 100 loans behind it: `low_observations = true`, and still shown |
| 11 | Default month before 2014-01: "not available". Plan F in the default month: "during forbearance". Otherwise "outside forbearance" |
| 12 | COVID-19 policy period: 2020-03 to 2023-10, both included |
| 13 | A loss is reported under the year of the **default** month. The loss month is kept too |
| 16 | One outcome per default: qualifying loss; loss not available; sold (code 15); another code; recovered and active; unresolved: still delinquent, RA, XX |

The `fact_default` query in the Technical Design §6.5 is the starting point. It reads the last record by month, so test it with a row after the exit row. A loan with exit code 03 and no 90+ month is a default in its exit month.

### 9.3 Measures

Every `agg_` table: grain columns, `measure, measure_type, numerator, denominator, loans_behind, value, low_observations, run_id, release, data_cut_off`. Counts and totals use denominator 1 and carry no low-observations mark. `value` is null when the denominator is 0. Rates are stored as fractions with 6 decimals.

| Table | Grain (plus `measure`) | Measures |
|---|---|---|
| `agg_delinquency_month` | Vintage, month | Active loans and balance; XX; RA; 30+ and 90+ by loans and by balance |
| `agg_default_curve` | Vintage, segment (and All), loan age | Cumulative default rate; beside it original loans, `age_complete`, `loans_below_age`, late-entry loans, unresolved defaults |
| `agg_loss_segment` | Vintage, segment (and All), loss type | Total loss, average, severity, loans with a loss value, credit exits without one. For code 15: total and loans only |
| `agg_exit` | Vintage, exit code | Loans, including "not ended" |
| `agg_default_outcome` | Vintage, default year, outcome | Defaults |
| `agg_forbearance_year` | Vintage, year, forbearance group | Loans in forbearance by calendar year; defaults, defaults that led to a loss and net loss by default year |
| `agg_state_month` | State, month, all vintages together | 30+ and 90+ rate, active loans, unemployment, mortgage rate |

An age without new defaults still needs a row in the curve. Build a complete list of ages first. The economic join must not change the number of loan-months.

### 9.4 Worked examples: these are required tests

| Rule | Input | Must return |
|---|---|---|
| BRL-14 | 200 active: 4 XX, 1 RA, 14 at 30+ | 14 ÷ 195 = 7.18% |
| BRL-04 | Losses $28,000 and $12,000 on $200,000 and $100,000 | Average $20,000, severity 13.33%. A third loan without a loss value changes neither |
| BRL-17 | Losses $28,000 and −$3,000 | One led to a loss; net $25,000 |
| BRL-01, 03, 16 | 90 days late in May, code 15 in December | Default in May; "sold (code 15)"; not in the main loss |
| BRL-13 | Default 2020, loss recorded 2022 | Reported under 2020 |
| BRL-08 | FICO 700 with LTV 85; FICO 680, 739, 740; LTV 80 and 81 | Group 5; every boundary on the documented side |
| BRL-10 | 99 and 100 loans | Mark for 99 only |
| BRL-12 | Feb 2020, Mar 2020, Oct 2023, Nov 2023 | Outside, inside, inside, outside |
| BRL-11 | Default in Dec 2013; default in May 2020 with plan F | "not available"; "during forbearance" |
| BRL-15 | Loans that left before age 60 | Stay in the denominator |
| TR-04 | Modified loan whose source age restarts | Calculated age continues |

## 10. Public filter and export: CMP-07

- **Private export:** every result, with marks.
- **Public export**, from `gold.pub_` tables only: hide a rate with fewer than 10 loans in its denominator, and any balance, loss, average or severity that comes from fewer than 10 loans. Show "hidden: too few loans". Hide numerator, denominator and `loans_behind` of a hidden value as well.
- **Protect totals.** If a hidden value can be calculated from the values shown, hide the next smallest value too, and repeat until nothing can be derived. Check across tables, not only inside one: the same total loss appears in the loss, forbearance and outcome views.
- **Prove it.** List every "total = sum of parts" relation as an equation and test which hidden values the shown values determine (Appendix C). Also handle the case where the hidden rest is 0. If one value can be derived, stop both exports.
- Write to a temporary folder and swap only after everything succeeded. A failed run leaves the previous export untouched.

## 11. Orchestration: CMP-09

One DAG, `credit_risk_pipeline`: manual start, no schedule, parameters `vintages` and `mode`, one active run at a time. Tasks and order follow the Technical Design §6.6. Each task only calls `python -m crp ...`, so the DAG holds no logic. Retry connection errors three times with growing waits. Never retry a failed check. `close_run` follows R5. Import and test the DAG in CI without a running Airflow server.

## 12. Server and delivery: CMP-11

- `infra/`: scripts to set up Ubuntu, users without root rights, SSH keys only, firewall, Docker, a systemd service, backup and restore. Running a script twice must be safe.
- `ci.yml`: on pull requests, on GitHub's runner: lint, secret scan, unit, SQL and integration tests.
- `release.yml`: on a version tag: confirm that CI passed for that commit.
- `deploy.yml`: started by hand with a tag, on the self-hosted runner: build, start, run a smoke test with made-up data in a separate storage area. If it fails, start the previous version again.
- The self-hosted runner must never run pull request code.
- Airflow and storage are not reachable from outside the server. Airflow opens through an SSH tunnel.
- Memory: Airflow 4 GB, Spark 4 GB, the rest 2 to 3 GB.

You write and test the scripts as far as possible. The owner runs them on the server. Report server results as "not run" until the owner has pasted them.

## 13. Report: CMP-10

You cannot click through Power BI Desktop, so do not claim that a page works. Deliver `docs/report-guide.md`: import steps, relationships, and for each page its visuals, fields, filters, texts and a checklist with expected numbers from the export. The report shows stored values. It never recalculates a rate.

| Page | Shows | AC |
|---|---|---|
| Portfolio | Active loans and balance, 30+ and 90+ by loans and balance, XX, RA | AC-06 |
| Default | Curve; comparison at age 60 with original loans, unresolved and loans not yet that old; exits; outcomes | AC-07 |
| Loss | Total, average, severity, loans, loans without a value; code 15 on its own line | AC-08 |
| Forbearance | Loans in forbearance; three default groups with loss; COVID-19 period | AC-23 |
| State and economy | Delinquency, active loans, unemployment, mortgage rate | AC-09 |
| Data quality | Checks, tag counts, quarantine, KPIs, source files, run | AC-10 |

**On every page:** Release 48, cut-off 30 June 2026, the definitions used, the run identifier (NFR-05), and "Loans acquired by Freddie Mac, sample of 50,000 per vintage; not all US mortgages" (RSK-02).
**On State and economy also:** an association is not proof of a cause (RSK-03); the rate survey changed on 17 November 2022 (RSK-12); sources: BLS, and Freddie Mac through FRED.

## 14. Tests

### 14.1 Made-up data: `tools/make_fixture.py`

Fixed random seed, published layout, three vintages, plus a file with the expected result for each planted case. Plant at least:

- **Keys and layout:** duplicate loan; duplicate loan-month, once identical and once different; missing loan ID; performance row without origination; file with one column removed; the same file sent twice; a changed file under the same name.
- **Values:** every placeholder code; HARP loan without DTI; month 13 in a date; text in a number; rate 0 and rate 50; balance 0 while active; negative remaining months.
- **Status:** XX; RA; jump from 01 to 03; the same jump across a missing month (must **not** be tagged); row after exit; first record 13 months after the first payment.
- **Loss:** wrong exit code; parts that differ by $0.02; empty loss, once explained and once unexplained; negative loss; sold under code 15 after a default; default 2020 with its loss in 2022.
- **Other:** a modified loan whose source age restarts; a loan too young for age 60 (O1); a loan in PR; plan F in January 2024; groups of exactly 9, 10, 99 and 100 loans.

### 14.2 Levels

Unit and SQL rule tests with local Spark; integration tests from producer to Silver with containers. Mark each test with its TC number, so a report can list TC, requirement and result. Fake only what lies outside the system: the BLS API.

### 14.3 Independent proof (TSK-19)

- `tools/recalculate.py` calculates delinquency for one month per vintage directly from the raw file, without Spark and without code from `src/crp` (AC-01).
- Forms for 20 defaults (AC-14) and five traced figures (AC-05). The filled forms contain loan IDs, so they stay in the private area. Only "20 of 20" goes into `evidence/`.

## 15. Tasks: done when

Every task also needs: `verify-crp` run with results shown, documents and `docs/decision-log.md` updated, no privacy finding.

| TSK | Done when | TC |
|---|---|---|
| 01 | `CLAUDE.md` as in Appendix A. `docker compose` starts Kafka and SeaweedFS in 4 GB. A test writes and reads a Delta table through the S3 interface. Versions are pinned. `python -m crp --help` works. A clean clone installs with the README commands only | — |
| 02 | The generator gives byte-identical files on two runs. Every item in §14.1 exists and has an expected result. `check-files` accepts the good files and rejects the bad one | TC-12 (files) |
| 03 | A pull request with a failing test or a planted fake key is blocked. A clean one is green | — |
| 04 | `control_totals.py` returns every 2007Q1 value in §5.3 exactly. The six sample files have 31 and 35 fields and 50,000 loans each. Real file names are in config. The first and last months are recorded | TC-34 |
| 05 | Lines = messages. A bad layout sends nothing. A changed file is blocked. Months arrive oldest first | TC-12 |
| 06 | Rows = lines. Sending twice, and duplicate keys inside one batch, add nothing. A restart after an interruption gives the same table | TC-11, TC-37 |
| 07 | Every planted row has exactly the expected tags, reason or quarantine. No placeholder remains as a value. Two runs give the same content | TC-13, TC-19 |
| 08 | All blocking checks of §8 have a test that makes them fail. A failed check stops the next step. Counts balance | TC-19, TC-21, TC-32 |
| 09 | Examples for BRL-01, 08, 11, 12 pass. No loan has two defaults. Plan F count equals the source | TC-14 (rule), TC-24, TC-27, TC-41 |
| 10 | BRL-14 returns 7.18%. 90+ ≤ 30+ ≤ denominator. The curve never falls, and its denominator is the same at every age. Age 60 exists for three vintages and every group | TC-02, TC-16, TC-17 |
| 12 | The export equals the Gold tables. A failed run keeps the old export. The guide for the Portfolio page is complete | TC-06 (owner), TC-20 |
| 20 | Scripts pass a syntax check and can run twice. The workflow deploys only tested tags. Rollback is written. The owner has pasted the server results | TC-39, TC-44, TC-45 (owner) |
| 11 | The DAG imports in CI. The order matches §6.6 of the Technical Design. A failed task gives a failed run, although `close_run` ran. Then the owner runs 2007 on the server, twice: it matches the control totals, and both runs are identical | TC-21 |
| 13 | Three vintages pass all blocking checks on the server. PySpark equals `control_totals.py` exactly. Run time and memory are recorded. Limits are proposed to the owner | TC-11, TC-31, TC-38 (owner runs) |
| 14 | Examples for BRL-04 pass. Main and code 15 totals equal the source, $0.00. Groups add up. Exit counts equal all loans | TC-03, TC-15, TC-28, TC-29 |
| 15 | Three groups add up to all defaults, all defaults with a loss, and the main loss. Outcomes add up to all defaults | TC-23, TC-25, TC-30 |
| 16 | One call, then the saved file. 51 states; gaps listed. The join keeps the number of loan-months. No key in any file or log | TC-18, TC-35, TC-42, TC-43 |
| 17 | 9 hidden, 10 shown; 99 marked, 100 not. Nothing hidden can be derived, also across tables. The private version is unchanged | TC-26, TC-36 |
| 18 | The guide covers six pages with all required texts. The owner has compared the pages with the checklist numbers | TC-04, TC-06 to TC-10, TC-33 (owner) |
| 19 | The recalculation matches exactly for three months. The owner has filled in both forms | TC-01, TC-05, TC-14 (owner) |
| 21 | A restore gives the same totals. A clean clone runs with the README. The traceability matrix shows Tested only where evidence exists. The release review is prepared | TC-22, TC-40 (owner) |

## 16. Report at the end of each task

At most 12 lines, in this order: 1. result in one sentence; 2. verification results with real numbers, marked Measured or Simulated; 3. what failed or was not run; 4. what differs from the documents; 5. what the owner must decide or do; 6. link to the pull request.

---

# Appendix A. `CLAUDE.md` (create in TSK-01)

```markdown
# Credit Risk Analytic

Batch pipeline for Freddie Mac loan data: files -> Kafka -> Bronze -> Silver (PySpark) -> Gold (Spark SQL) -> Parquet.
Specification: docs/MVP_BUILD_PROMPT.md, Part 2. Read the sections your task names before you write code.

## Always
- Code changes run in /pstack:poteto-mode. One TSK = one branch = one pull request.
- After every code change run the verify-crp skill, suite fast. Before a pull request: suite full. Show the results.
- Say first what failed or was not run. Never invent a number. Never change a rule or an expected value to pass a test.
- Silver cleans, Gold decides. No business rule in Silver. No limit, date or path in code or SQL: use config/.
- Money is decimal. Missing stays missing. A tag never removes a row.

## Never
- Print, log or commit a real loan line, a loan ID or a key. Do not open .env.
- Merge, tag, deploy, force-push or delete data. The owner does that.
- Write to a source folder.
- Compare the sample with control totals of the full dataset.

## Commands
python -m crp run --env dev --source files     # whole pipeline on made-up data
python -m crp verify --suite fast              # after every change
python -m crp verify --suite full              # before a pull request
```

# Appendix B. Reference SQL for `agg_delinquency_month`

Run in Spark 4.1.1 on made-up rows. It returned the BRL-14 example: 0.071795. It shows the long format (R1) and the balance rates (R2). `upb` is the balance column of `fact_loan_month`. Add `run_id, release, data_cut_off` as parameters.

```sql
-- grain: vintage, month, measure | BRL-02, BRL-10, BRL-14
WITH base AS (
  SELECT vintage, month_key,
         COUNT(*)                         AS active_loans,
         SUM(upb)                         AS active_balance,
         COUNT_IF(status_code = 'XX')     AS loans_xx,
         COUNT_IF(status_code = 'RA')     AS loans_ra,
         COUNT(months_delinquent)         AS den_loans,
         COUNT_IF(months_delinquent >= 1) AS n30,
         COUNT_IF(months_delinquent >= 3) AS n90,
         COALESCE(SUM(upb) FILTER (WHERE months_delinquent IS NOT NULL), 0) AS den_balance,
         COALESCE(SUM(upb) FILTER (WHERE months_delinquent >= 1), 0)        AS b30,
         COALESCE(SUM(upb) FILTER (WHERE months_delinquent >= 3), 0)        AS b90
  FROM fact_loan_month
  WHERE exit_code IS NULL
  GROUP BY vintage, month_key
),
long AS (
  SELECT vintage, month_key,
         STACK(8,
           'active_loans',         'count', CAST(active_loans   AS DECIMAL(18,2)), CAST(1 AS DECIMAL(18,2)),           active_loans,
           'active_balance',       'total', CAST(active_balance AS DECIMAL(18,2)), CAST(1 AS DECIMAL(18,2)),           active_loans,
           'loans_xx',             'count', CAST(loans_xx       AS DECIMAL(18,2)), CAST(1 AS DECIMAL(18,2)),           loans_xx,
           'loans_ra',             'count', CAST(loans_ra       AS DECIMAL(18,2)), CAST(1 AS DECIMAL(18,2)),           loans_ra,
           'rate_30_plus_loans',   'rate',  CAST(n30            AS DECIMAL(18,2)), CAST(den_loans AS DECIMAL(18,2)),   den_loans,
           'rate_90_plus_loans',   'rate',  CAST(n90            AS DECIMAL(18,2)), CAST(den_loans AS DECIMAL(18,2)),   den_loans,
           'rate_30_plus_balance', 'rate',  CAST(b30            AS DECIMAL(18,2)), CAST(den_balance AS DECIMAL(18,2)), den_loans,
           'rate_90_plus_balance', 'rate',  CAST(b90            AS DECIMAL(18,2)), CAST(den_balance AS DECIMAL(18,2)), den_loans
         ) AS (measure, measure_type, numerator, denominator, loans_behind)
  FROM base
)
SELECT vintage, month_key, measure, measure_type, numerator, denominator,
       CAST(loans_behind AS INT)                                 AS loans_behind,
       CAST(numerator / NULLIF(denominator, 0) AS DECIMAL(18,6)) AS value,
       measure_type = 'rate' AND loans_behind < :low_obs_limit   AS low_observations
FROM long
```

# Appendix C. Reference check for hidden public values

Tested on small examples: one hidden part of a shown total is found; two hidden parts are not. It finds values that follow exactly from sums. It does not know that counts cannot be negative, so test the case "hidden rest = 0" separately.

```python
from fractions import Fraction


def derivable(equations: list[dict[str, int]], hidden: set[str]) -> set[str]:
    """Return the hidden cells that the shown cells determine.

    Each equation maps cell name to coefficient and sums to zero, for example
    {"total": 1, "group_1": -1, "group_2": -1}.
    """
    cols = sorted(hidden)
    rows = [[Fraction(eq.get(c, 0)) for c in cols] for eq in equations]
    rows = [r for r in rows if any(r)]
    lead = 0
    for c in range(len(cols)):
        pivot = next((i for i in range(lead, len(rows)) if rows[i][c]), None)
        if pivot is None:
            continue
        rows[lead], rows[pivot] = rows[pivot], rows[lead]
        rows[lead] = [x / rows[lead][c] for x in rows[lead]]
        for i in range(len(rows)):
            if i != lead and rows[i][c]:
                k = rows[i][c]
                rows[i] = [a - k * b for a, b in zip(rows[i], rows[lead])]
        lead += 1
    return {
        cols[next(i for i, x in enumerate(r) if x)]
        for r in rows
        if sum(1 for x in r if x) == 1
    }
```
