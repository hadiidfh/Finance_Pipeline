# Data Quality Check with PySpark: Credit Risk Analytic

**What this file is.** Part 1 holds the commands you paste into Claude Code in VS Code, one at a time. Part 2 is the specification those commands tell Claude to read. Keep this file in the root of `Exploration_Fix`.

**Where the numbers come from.** The counts marked *measured* were taken on 2026-12-31 by streaming every line of all 12 quarterly files with a separate profiling program, not with PySpark. They serve as control totals: your PySpark code must reproduce them. If it does not, find out why before you trust either number.

---

# PART 1. COMMANDS TO PASTE

## Step 0. Prepare once (you do this by hand)

1. Install the plugin in Claude Code, if you have not yet:

   ```text
   /plugin marketplace add cursor/plugins
   /plugin install pstack@cursor-plugins
   /pstack:setup-pstack
   ```

2. Open `Exploration_Fix` in VS Code, preferably through WSL 2. Run `git init`. pstack works best from a clean Git repository.
3. After Step 1 has created `.env.example`, copy it to `.env` and type your BLS key there yourself. Never paste the key into the chat.

## Step 1. Scaffold and made-up test data

The verification skill needs something it can run, and this folder is still empty. That is why a small scaffold comes first.

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2, completely. Do PHASE 1 only: project scaffold, config, .gitignore, .env.example, and the made-up fixture files with planted errors. Done when `python -m dq.run --mode fixture --step stage` finishes and `pytest -q` passes. Do not start Phase 2. Do not open .env.
```

## Step 2. Create the verification skill

```text
/pstack:create-verification-skill
```

When Claude asks what must be verified, answer with this:

```text
This is a batch PySpark data quality project. There is no server, API endpoint or UI. The "app" is the command `python -m dq.run`. After every code change, verify all of these and show the evidence:

1. UNIT TESTS: `pytest -q` passes.
2. PLANTED ERRORS: run `--mode fixture` from start to end. Every planted error gets exactly the expected error_tags, and every clean row gets [].
3. BALANCE (our version of debit = credit): for each file, rows received = rows clean + rows quarantined, difference 0. Total Actual Loss by exit code is the same before and after, difference $0.00.
4. IDEMPOTENCY: run the same step twice. Row counts, tag counts, metrics and total loss are identical, and no row is added.
5. CONTROL TOTALS: when real data is configured, run `--mode pilot` (2007Q1) and compare with section 9 of PROMPT_Data_Quality_PySpark.md. Difference must be 0.
6. API CACHE: the BLS client makes one call, then reuses the saved response. Test it with a stand-in, never with the real API.
7. PRIVACY: no API key and no real loan row in logs, tests, Git-tracked files or your chat output. Report only counts and line numbers.

Make items 1-4, 6 and 7 the default. Run item 5 only when I ask, or before a phase is closed, because it reads 19.5 million rows.
```

## Step 3. Build phase by phase

Paste one command, review the result, commit, then paste the next. Start a new chat for each phase.

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 2 only (staging and layout check). Verify with the project's verification skill, including the pilot control totals.
```

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 3 only (typing, and BAGIAN A profiling). Verify with the project's verification skill, including the pilot control totals.
```

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 4 only (BAGIAN B rules and BAGIAN C error_tags). Verify with the project's verification skill, including the pilot control totals.
```

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 5 only (BAGIAN D metrics). Verify with the project's verification skill, including the pilot control totals.
```

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 6 only (BAGIAN E cleaning, metrics after cleaning, transformation rule catalogue). Verify with the project's verification skill.
```

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 7 only (BLS and FRED economic data). Verify with the project's verification skill. The key is in .env as BLS_API_KEY; read it in code only, never print it.
```

```text
/pstack:poteto-mode Read PROMPT_Data_Quality_PySpark.md, Part 2. Do PHASE 8 only (full run of 12 quarters and the final report). Run one quarter at a time and compare every control total in section 9.
```

## Step 4. Every later feature or bug fix

Do not ask for code directly. Start every coding task with `/pstack:poteto-mode`, name one result, and give a check that can pass or fail:

```text
/pstack:poteto-mode [task]. Follow PROMPT_Data_Quality_PySpark.md, Part 2. Add tests for [normal case] and [error case]. Verify with the project's verification skill.
```

Examples for this project:

```text
/pstack:poteto-mode Add a rule that tags loans whose first payment date is 2 or more years after the vintage year (WARN, tag SEASONED_LOAN). Expected on real data: 1,112 / 364 / 347 loans for 2007 / 2015 / 2020. Add fixture rows for exactly 1 year and exactly 2 years. Verify with the project's verification skill.
```

```text
/pstack:poteto-mode Fix: the second run of --step clean changes the row count of cleaned_v1.csv. Write a failing test first, then make the write replace the same quarter. Verify idempotency with the project's verification skill.
```

When commands, folders or steps change, run `/pstack:maintain-verification-skill` so that the verification skill stays correct.

---

# PART 2. SPECIFICATION

## 1. Role, goal and boundaries

You are a senior data engineer. Build a PySpark data quality check for the Freddie Mac Single-Family Loan-Level Dataset, Release 48. The main result is a **catalogue of transformation rules** for the Silver layer, each supported by evidence from the data. The assignment sections BAGIAN 0 and A to E below are the required report structure.

Boundaries:

- Follow the BRD (*Business Requirements & Scope* v1.1) and the *Technical Design* v1.0. The IDs used here (BRL, FR, DR, CTL, ASM, TR) come from those documents.
- **Silver cleans, Gold decides** (ADR-04). This project types, checks, tags and quarantines. It may *measure* Gold rules such as default, but must not store them in cleaned tables.
- Out of scope: Kafka, Airflow, SeaweedFS, Power BI, PD, LGD, EAD.
- Use your own PySpark checks, no quality framework (ADR-09).
- Never invent a result. If a check finds nothing, write "0 found". The "150 duplicate rows" and "row 102" in the assignment are only examples of the format.
- Source folders are read-only. Never write, rename or delete anything there.
- Freddie Mac's terms prohibit passing the dataset on. Never put real loan rows in chat output, tests, logs or Git. Report counts, file names and line numbers. The report with example rows is written locally to `outputs/private/`.
- Working method: code changes are made in `/pstack:poteto-mode`. A task is finished only after you have run the project's verification skill yourself and shown its results. If a check fails or was not run, say so.
- If something here contradicts the data, stop and report it. Do not adjust a rule to make a check pass.

## 2. Inputs

Source folder (Windows): `B:\Download\Data Engineering\Project 2\Project_2\Dataset\All Data`
The same folder in WSL is normally `/mnt/b/Download/Data Engineering/Project 2/Project_2/Dataset/All Data`. Put the path in config, never in code.

| File | Content |
|---|---|
| `FREDDIEMAC/historical_data_2007.zip`, `_2015.zip`, `_2020.zip` | Each holds 4 inner zips `historical_data_YYYYQn.zip`. Each inner zip holds `orig_YYYYQn.txt` and `perf_YYYYQn.txt` |
| `FREDDIEMAC/file_headers_july_2026.zip` | Two header files, names separated by a pipe |
| `FREDDIEMAC/mortgage30us.zip` | `weekly,_ending_thursday.csv` (30-year mortgage rate) |
| `FRED_MORTGAGE30s/State_level_unemployment_rate.zip` | `monthly.csv`: unemployment, 51 columns (50 states + DC). The folder name is misleading |
| `METADATA_FREDDIEMAC/` | User guide and release notes (PDF) |

Loan files are pipe-delimited text without a header or quotes. Unpacked, they are about 44 GB. Spark cannot read a zip file.

**Origination, 31 columns in this order**
`fico, first_payment_date, first_time_homebuyer, maturity_date, msa, mi_pct, units, occupancy, cltv, dti, orig_upb, ltv, orig_rate, channel, prepay_penalty, amortization_type, state, property_type, postal_code, loan_id, loan_purpose, orig_term, num_borrowers, seller_name, super_conforming, pre_harp_loan_id, special_program, harp_indicator, valuation_method, interest_only, vantage_score`

**Performance, 35 columns in this order**
`loan_id, report_month, current_upb, status_code, source_loan_age, remaining_months, defect_settlement_date, modification_flag, exit_code, exit_date, current_rate, non_interest_upb, last_paid_due_date, mi_recoveries, net_sales_proceeds, non_mi_recoveries, total_expenses, legal_costs, maintenance_costs, taxes_insurance, misc_expenses, actual_loss, cum_mod_cost, step_rate_flag, payment_deferral_flag, eltv, removal_upb, accrued_interest, disaster_flag, assistance_plan, current_mod_cost, interest_bearing_upb, mi_cancel_flag, servicer_name, cramdown_cost`

## 3. Where the documents and the data disagree

Use the default below, and list all of these in the final report as open decisions for the owner.

| # | Document says | Data shows | Default in this project |
|---|---|---|---|
| D1 | Sample files, 50,000 loans per vintage (FR-01, AC-11, `dq_loan_count` = Block) | The folder holds the **full** dataset: 1,238,192 / 1,474,376 / 3,913,740 loans | `dataset_scope: full`, with expected counts from config. Setting `sample` expects 50,000. The owner must either change the BRD (a change request) or download `sample_YYYY.zip` |
| D2 | State unemployment comes from the BLS API (IR-02, ADR-10) | The folder holds a FRED export of the same measure | Use the BLS API. Use the FRED file only to cross-check, never as the source |
| D3 | 31 and 35 columns still to be confirmed (ASM-09) | Confirmed on all 6,626,308 + 388,573,605 lines | Close ASM-09 |
| D4 | Tolerance for loss components open (ASM-05) | Difference is $0.00 on all 106,355 rows that have a loss | Propose a tolerance of $0.01 |
| D5 | Limit for status jumps open (ASM-05) | 0.0457% (2007), 0.0055% (2015), 0.0033% (2020) of month-to-month steps | Propose a warning above 0.05% per vintage |
| D6 | 51 unemployment series | Loans also exist in GU, PR and VI: 5,702 / 673 / 1,042 loans | Keep the loans; show unemployment as "not available" |
| D7 | Vintages are compared at loan age 60 (BRL-05) | 7,254 (2007) and 41,473 (2015) loans first appear more than 12 months after their first payment date | Tag `LATE_ENTRY`. Early defaults of these loans cannot be seen. The owner decides how to treat them |
| D8 | Default is 90+ days, or exit 02/03/09 (BRL-01). RA is not a number | 371 / 73 / 0 rows have RA before the loan has any 90+ row or credit exit | Tag `RA_BEFORE_90`. The default month could be recorded late |
| D9 | Real data only in the virtual machine (design principle, §2 of the Technical Design) | This profiling (TSK-04) reads real data on the laptop | Keep all outputs local and out of Git; the owner accepts or changes this |

---

## 4. BAGIAN 0: DATA UNDERSTANDING

Put this text in the report. Check it and improve the wording, but keep the facts.

### 4.1 Explanation

The **Single-Family Loan-Level Dataset, Standard Dataset, Release 48 (October 2026)** is published by **Freddie Mac**, a US company that buys and guarantees home mortgages. It belongs to the field of banking and mortgage credit risk. It covers fully amortizing, fixed-rate, single-family loans: one record with the loan's features at the start, then one record per month until the loan ends or the data stops on 30 June 2026. This project uses the 2007, 2015 and 2020 vintages. Freddie Mac publishes the data to increase transparency and to help investors build better credit performance models. Two public economic sources add context: state unemployment (US Bureau of Labor Statistics) and the 30-year mortgage rate (Freddie Mac's survey, published through FRED).

The dataset is interesting because the three vintages lived through very different conditions: 2007 loans met the housing crisis, 2015 loans had a calmer start, and 2020 loans began during COVID-19. It also shows why banking data needs careful quality rules. Some codes look like values (FICO 9999), a borrower who is 90 days late has defaulted but may never cause a loss, forbearance raises delinquency without always causing a loss, and an empty loss does not mean zero. The domain concepts are delinquency, default, loss severity, loan-to-value (LTV), credit score (FICO), vintage analysis and forbearance.

### 4.2 Data grain

| Table | One row tells us | Key |
|---|---|---|
| Origination | One mortgage as it looked when it started: borrower, property and loan terms | `loan_id` |
| Performance | The status of one mortgage in one reporting month: balance, days late, and, in the last month, how it ended | `loan_id` + `report_month` |
| State unemployment | The seasonally adjusted unemployment rate of one state in one month | `state` + `month` |
| Mortgage rate | The national average 30-year fixed rate for one week | `week_date` |

### 4.3 Table A: quick overview (measured)

| Aspect | Column(s) | Result |
|---|---|---|
| Missing values | `dti`, `fico`, `ltv`, `cltv`, `num_borrowers`, `msa` | DTI is the largest: 29,013 / 121,533 / 135 loans |
| Inconsistent category | `seller_name`, `servicer_name` | The same company under several names. All coded columns are clean |
| Outlier detection | `orig_upb`, `current_rate`, `actual_loss`, `ltv` | 202 monthly rows with an interest rate above 12% |
| Invalid format | none | 0 dates or numbers that cannot be read |
| Duplicates | `loan_id`; `loan_id` + `report_month` | 0 rows |

---

## 5. BAGIAN A: DATA DIAGNOSTIC REPORT

Produce the Data Health Summary with the columns **Aspek | Temuan (per kolom) | Risiko | Contoh Baris Error**. Fill it from your own PySpark results and compare with the measured values below (order: 2007 / 2015 / 2020).

| Aspek | Temuan (measured) | Risiko | First example (file, line) |
|---|---|---|---|
| Missing: FICO = 9999 | 1,044 / 44 / 566 loans | Read as a real score, 9999 raises the average and puts the loan in the best segment | private |
| Missing: DTI = 999 | 29,013 / 121,533 / 135. In 2015, 121,475 of these are HARP loans, where DTI is never disclosed. Only 58 are truly missing | Imputing HARP loans would create false incomes | private |
| Missing: LTV = 999 | 120 / 26 / 0 | The loan cannot be placed in a FICO × LTV group | private |
| Missing: MSA empty | 278,037 / 163,922 / 319,506 | Not an error: empty means outside a metropolitan area, or unknown | find in code |
| Missing: Actual Loss empty on exit 02/03/09/15 | 10,527 / 72 / 127 loans. **All** are explained: a defect settlement date exists, or the exit is within 3 months of the cut-off | Filling with 0 would understate losses | find in code |
| Not available: VantageScore = 9999 | 100% of loans | The column has no information; do not use it | private |
| Not available: ELTV = 999 | 69,404,893 / 37,164,493 / 12,178,392 rows; it is only provided from April 2017 | Read as a ratio, 999 would dominate | private |
| Inconsistent category | Seller names such as `QUICKEN LOANS INC.` and `QUICKEN LOANS, LLC`; `PRIMELENDING A PLAINS CAPITAL CO` and `PRIMELENDING, A PLAINSCAPITAL COMPANY` | Grouping by seller splits one company | find in code |
| Outlier: monthly rate above 12% | 202 / 0 / 0 rows, up to 99.999%, all on modified loans | Distorts interest calculations | private |
| Outlier: original rate = 0 | 1 / 0 / 0 | Impossible for these loans | private |
| Outlier: original term above 480 months | 2 / 2 / 1 | Unusual, but matches the loan's own dates | private |
| Invalid format | 0 / 0 / 0 for every date and number | None found | none |
| Logic: term differs from its dates | 1 / 0 / 0 | Wrong maturity | private |
| Logic: balance 0 while still active | 16 / 5 / 0 rows | Counted as active with no balance | private |
| Logic: status rises more than one step in a month | 33,278 / 5,551 / 6,912 rows | Status or reporting problem | private |
| Logic: missing months inside a loan's history | 844 / 18 / 4 gaps | The loan disappears from the monthly rate | private |
| Duplicates | 0 loans, 0 loan-months | None found | none |

The repository is public, so this table does not name the lines. They would show a part of the dataset (BRL-07, [decision log](decision-log.md), O10).

Requirements:

- For every aspect with findings, save **3 example rows** to `outputs/private/examples.csv`: `rule_id, source_file, line_no`, then the full row content. The assignment requires index plus content. `line_no` counts from 1 in the source file.
- The versions in Git and in chat contain only `rule_id, source_file, line_no`.
- Profile every column: rows, empty count, placeholder count, distinct count, and min, median, max for numbers.

---

## 6. BAGIAN B: DATA VALIDATION FRAMEWORK

Keep the rules as data (one list or YAML), not as scattered `if` statements. Each rule has: `rule_id, tag, category, table, severity, description, condition, action, brd_ref`.

Severity:

- **ERROR**: the value cannot be right.
- **WARN**: unusual, needs a decision.
- **INFO**: expected and documented, but transformations must handle it.

Action: only rules marked *Quarantine*, *Reject* or *Block* remove data from the flow. Everything else keeps the row and tags it. BRD §8.3 says "report, do not correct".

Expected counts are measured, in the order 2007 / 2015 / 2020. **O** = origination, **P** = performance.

### 6.1 Schema rules

| ID | Tag | Rule | Severity, action | Ref | Expected |
|---|---|---|---|---|---|
| SCH-01 | `LAYOUT_MISMATCH` | O has 31 fields, P has 35, on every line | ERROR, Reject file | FR-02, CTL-04 | 0 |
| SCH-02 | `MISSING_KEY` | `loan_id` and `report_month` are present | ERROR, Quarantine | BRD §8.3 | 0 |
| SCH-03 | `INVALID_NUMBER`, `INVALID_DATE` | Every non-empty number and YYYYMM date can be converted. `remaining_months` is a signed integer, because it can be negative | ERROR, Quarantine | CMP-04 | 0 |
| SCH-04 | `DUPLICATE_LOAN`, `DUPLICATE_LOAN_MONTH` | One O row per loan; one P row per loan and month. Identical copies: keep one, quarantine the rest. Different copies: quarantine all | ERROR, Quarantine | BRD §8.3, CMP-04 | 0 |
| SCH-05 | `INVALID_LOAN_ID` | Matches `^[FA]\d{2}Q[1-4]\d{7}$`, and its year equals the vintage | ERROR | User guide | 0 |
| SCH-06 | `ID_QUARTER_MISMATCH` | The quarter in the ID equals the file's quarter | WARN | User guide | O: 0 / 0 / 1 |
| SCH-07 | (table check) | Distinct loans per vintage equal the config value | Block | FR-01, D1 | 1,238,192 / 1,474,376 / 3,913,740 |

### 6.2 Value rules

| ID | Tag | Rule | Severity | Ref | Expected |
|---|---|---|---|---|---|
| VAL-01 | `FICO_MISSING` | 300 to 850; 9999 = not available | INFO | FR-03 | O: 1,044 / 44 / 566 |
| VAL-02 | `DTI_MISSING`, `DTI_NOT_APPLICABLE` | 0 to 65; 999 = missing, or not applicable when HARP = Y | INFO | FR-03 | missing 29,013 / 58 / 135; not applicable 0 / 121,475 / 0 |
| VAL-03 | `LTV_MISSING`, `CLTV_MISSING` | 999 = not available | INFO | FR-03 | LTV 120 / 26 / 0; CLTV 126 / 27 / 14 |
| VAL-04 | `LTV_OUT_OF_RANGE` | LTV 6 to 105 and CLTV 6 to 200. For HARP loans, or loans from 2018Q2 on, 1 to 998 | ERROR | User guide | 0 |
| VAL-05 | `RATE_INVALID` | O: above 0 and at most 12. P: above 0 and at most 12 | ERROR | Data profile | O: 1 / 0 / 0; P: 202 / 0 / 0 |
| VAL-06 | `UPB_NEGATIVE`, `UPB_ZERO_ACTIVE` | Balance is never negative, and is above 0 while there is no exit code | ERROR | TD §6.3 | 0; P: 16 / 5 / 0 |
| VAL-07 | `STATUS_NOT_LISTED` | Two digits, `RA` or `XX` | ERROR | BRL-02 | 0. There are also no XX rows in this release; keep the XX logic anyway |
| VAL-08 | `LOSS_SIGN_UNUSUAL` | Net sales proceeds and recoveries are normally ≤ 0, total expenses ≥ 0 (since Release 47) | WARN, **do not flip the sign** | BRD §2.5 | proceeds above 0: 350 / 10 / 2; non-MI recoveries above 0: 124 / 3 / 0; expenses below 0: 387 / 36 / 14 |

### 6.3 Category consistency rules

| ID | Tag | Rule | Severity | Ref | Expected |
|---|---|---|---|---|---|
| CAT-01 | `EXIT_CODE_NOT_LISTED` | 01, 02, 03, 09, 15, 16, 96 or empty | ERROR | User guide | 0 |
| CAT-02 | `CATEGORY_MISMATCH` | first-time buyer {Y, N, 9}; occupancy {P, I, S, 9}; channel {R, B, C, T, 9}; purpose {P, C, N, R, 9}; property {SF, PU, CO, CP, MH, 99}; units {1–4, 99}; modification {Y, P, empty}; assistance plan {F, R, T, empty}; deferral {C, P, empty}; MI cancel {Y, N, 7} | ERROR | User guide | 0 |
| CAT-03 | `STATE_NO_SERIES` | Valid state; GU, PR and VI have no unemployment series | INFO | FR-08, D6 | O: 5,702 / 673 / 1,042 |
| CAT-04 | `PLAN_BEFORE_2014` | Assistance plan is only filled from January 2014 | WARN | BRL-11 | 0 |
| CAT-05 | `NAME_VARIANT` | Seller name is in the mapping table under a different standard name | INFO | Data profile | count from your mapping table |

### 6.4 Cross-field rules

| ID | Tag | Rule | Severity | Ref | Expected |
|---|---|---|---|---|---|
| CRS-01 | `TERM_DATE_MISMATCH` | First payment is before maturity, and term = months between them + 1 | ERROR | User guide | O: 1 / 0 / 0 |
| CRS-02 | `CLTV_BELOW_LTV` | CLTV ≥ LTV | ERROR | User guide | 0 |
| CRS-03 | `UPB_PARTS_MISMATCH` | Balance = interest-bearing + non-interest-bearing part. Tolerance $0.01, or $1,000 when source loan age ≤ 6, because balances are rounded then | ERROR | User guide | 0 with this tolerance (without it: 23 / 0 / 6,578) |
| CRS-04 | `LOSS_WRONG_CODE` | A loss exists only with exit code 02, 03, 09 or 15 | WARN | BRD §8.3 | 0 |
| CRS-05 | `LOSS_MISSING_EXPLAINED`, `LOSS_MISSING_UNEXPLAINED` | If the loss is empty on 02/03/09/15, there is a defect settlement date, or the exit is in April to June 2026 | INFO / ERROR | User guide | explained 10,527 / 72 / 127; unexplained 0 |
| CRS-06 | `LOSS_PARTS_MISMATCH` | `removal_upb + net_sales_proceeds + accrued_interest + total_expenses + mi_recoveries + non_mi_recoveries = actual_loss`, tolerance $0.01. Total expenses = its four parts | WARN | BRD §8.3, D4 | 0 |
| CRS-07 | `EXIT_DATE_DIFF` | Exit date differs from the reporting month by more than 1 month. One month is normal, mostly since October 2025, when the reporting cycle changed | WARN | User guide | P: 242 / 6 / 15 |

### 6.5 Business and contextual rules

| ID | Tag | Rule | Severity | Ref | Expected |
|---|---|---|---|---|---|
| BUS-01 | `STATUS_JUMP` | From one month to the next, status rises by at most 1. Compare numbers only, and only consecutive months | WARN, never correct | BRL-06, D5 | 33,278 / 5,551 / 6,912 |
| BUS-02 | `ORPHAN_PERFORMANCE` | Every P row has a clean O row | ERROR, Quarantine | BRD §8.3 | 0 |
| BUS-03 | `ROW_AFTER_EXIT` | The exit record is the loan's last record | WARN | BRD §8.3 | 0 |
| BUS-04 | `MONTH_GAP` | No missing month between two records of a loan | WARN | BRL-14 | 844 / 18 / 4 |
| BUS-05 | `LATE_ENTRY` | The first record is at most 12 months after the first payment date. Tag the first record only | WARN | BRL-05, D7 | 7,254 / 41,473 / 0 |
| BUS-06 | `SOURCE_AGE_RESTARTED` | On a modified loan, source age is below the calculated age. Tag the first such row per loan | INFO | TR-04 | 74,414 / 13,167 / 13,666 loans |
| BUS-07 | `SEGMENT_UNKNOWN` | FICO or LTV missing, so the group is "Unknown" | INFO | BRL-08 | O: 1,164 / 70 / 566 |
| BUS-08 | `RA_BEFORE_90` | RA appears before any 90+ row or credit exit | WARN | BRL-01, D8 | 371 / 73 / 0 rows |
| BUS-09 | `CREDIT_EXIT_NOT_90` | Exit 02/03/09 while the status in that row is 00, 01 or 02 | WARN | BRL-01 | 1,718 / 342 / 182 |
| BUS-10 | `MI_EXPECTED` | LTV above 80, no mortgage insurance, not HARP | WARN | Industry practice | O: 3,138 / 1,782 / 1,153 |

This gives 7 schema, 8 value, 5 category, 7 cross-field and 10 business rules. The assignment asks for at least 3, 4, 2, 1 and 2.

---

## 7. BAGIAN C: ERROR TAGGING SYSTEM

- Add `error_tags` (`array<string>`) to both tables. A clean row has an empty list `[]`, never null.
- Add `max_severity` (`ERROR`, `WARN`, `INFO` or `NONE`), worked out from the rule list, so that expected INFO tags are not counted as errors.
- A condition that returns null counts as "not violated". Missing values have their own tags.
- A row can carry several tags. Order them by rule ID, so that two runs give the same list.
- Statistical outliers go into a separate column `outlier_flags` (for example `["orig_upb"]`). A large loan is not an error.
- Save quarantined rows to `quarantine/` with `rule_id`, reason, `source_file` and `line_no`.
- Check: count the rows per tag and compare with section 6.

---

## 8. BAGIAN D: DATA QUALITY METRICS

Calculate each metric per table and vintage, plus a total. Save the numerator and denominator beside every percentage.

| Metric | Definition |
|---|---|
| Completeness score | 1 − missing cells ÷ applicable cells, over the 21 columns below. Missing = empty **or** a "not available" code. DTI of HARP loans is not applicable, so it leaves the denominator |
| Invalid rate | Rows with at least one ERROR tag ÷ all rows |
| Duplicate rate | Extra copies of a key ÷ all rows |
| Category consistency score | Values in the published list ÷ non-empty values, over all CAT-01 and CAT-02 columns |
| Date validity score | Dates that can be converted ÷ non-empty dates |
| Outlier rate | Values outside Q1 − 1.5 × IQR and Q3 + 1.5 × IQR ÷ non-missing values, per column **and vintage** |

The 21 completeness columns: `loan_id, first_payment_date, maturity_date, orig_upb, orig_rate, orig_term, amortization_type, state, fico, first_time_homebuyer, mi_pct, units, occupancy, cltv, dti, ltv, channel, property_type, postal_code, loan_purpose, num_borrowers`.
Codes that mean missing: fico 9999; mi_pct, cltv, dti, ltv 999; units, property_type, num_borrowers 99; first_time_homebuyer, occupancy, channel, loan_purpose 9; postal_code 000.

**Values before cleaning (measured, origination)**

| Metric | 2007 | 2015 | 2020 |
|---|---|---|---|
| Completeness | 99.8796% | 99.9985% (99.6062% if HARP DTI is counted as missing) | 99.9991% |
| Duplicate rate | 0% | 0% | 0% |
| Category consistency | 100% | 100% | 100% |
| Date validity | 100% | 100% | 100% |
| Rows with an ERROR tag | 2 | 0 | 0 |

**Outliers before cleaning (measured, IQR limits per vintage)**

| Column | 2007: limits, count | 2015: limits, count | 2020: limits, count |
|---|---|---|---|
| fico | below 546.5: 1,749 | below 613: 9,035 | below 642: 32,138 |
| ltv | 35 to 107: 63,865 | 38 to 110: 74,236 | 30 to 110: 77,977 |
| cltv | 25 to 129: 21,879 | 37.5 to 113.5: 71,568 | 30 to 110: 76,246 |
| dti | 2.5 to 70.5: 545 | 4.5 to 64.5: 640 | 3.5 to 63.5: 924 |
| orig_upb | above $439,500: 3,865 | above $551,000: 23,182 | above $662,000: 73,186 |
| orig_rate (%) | 5.375 to 7.375: 24,212 | 3.0 to 5.0: 38,971 | 1.8125 to 4.3125: 79,391 |
| actual_loss (exit 02/03/09) | above $238,058 or below −$72,051: 2,840 | above $110,917 or below −$60,418: 131 | above $53,606 or below −$27,589: 127 |

Do not apply IQR to `mi_pct` or `orig_term`: most values are identical, so normal loans would be flagged. Use exact percentiles for origination and loss. Approximate percentiles can move a limit slightly; if you use them, state it.

---

## 9. CONTROL TOTALS (measured)

Your PySpark results must match these exactly.

| Check | Pilot: 2007Q1 | 2007 | 2015 | 2020 |
|---|---|---|---|---|
| Origination rows = distinct loans | 302,331 | 1,238,192 | 1,474,376 | 3,913,740 |
| Performance rows | 19,455,523 | 74,571,767 | 103,325,304 | 210,676,534 |
| Rows with an Actual Loss | 24,436 | 101,744 | 3,441 | 1,170 |
| Status steps compared (BUS-01 denominator) | 19,033,453 | 72,806,167 | 101,837,741 | 206,757,329 |
| STATUS_JUMP | 7,049 | 33,278 | 5,551 | 6,912 |
| MONTH_GAP | 199 | 844 | 18 | 4 |
| UPB_ZERO_ACTIVE | 3 | 16 | 5 | 0 |
| RATE_INVALID (performance) | 29 | 202 | 0 | 0 |
| Rows with plan F | 26,301 | 117,905 | 503,326 | 569,942 |
| Loans meeting BRL-01 (measure only, do not store) | 47,461 | 203,926 | 59,872 | 75,021 |

Exit codes, count of loans:

| Code | 2007 | 2015 | 2020 |
|---|---|---|---|
| 01 | 1,054,657 | 1,135,569 | 1,397,973 |
| 02 | 14,584 | 1,138 | 541 |
| 03 | 28,603 | 425 | 51 |
| 09 | 63,623 | 1,334 | 429 |
| 15 | 5,461 | 616 | 276 |
| 16 | 27,929 | 2,589 | 1,050 |
| 96 | 12,787 | 1,499 | 8,257 |

Total Actual Loss in US dollars (CTL-03, tolerance $0.00):

| Code | 2007 | 2015 | 2020 |
|---|---|---|---|
| 02 | 1,247,416,182.52 | 16,927,197.70 | 3,855,677.66 |
| 03 | 2,292,477,397.79 | 15,842,035.24 | private |
| 09 | 5,114,498,651.58 | 51,567,191.45 | 11,071,695.58 |
| 15 | 488,885,526.01 | 20,396,962.20 | 9,740,921.63 |

One total is private: at most 51 loans are behind it, and it is not documented that at least 10 of them have a loss (BRL-18).

Facts you may rely on: rows of one loan are next to each other and in month order; no loan appears in two quarterly files. You can therefore process one quarter at a time, and window functions stay correct.

---

## 10. BAGIAN E: CLEANING PIPELINE

Keep two results apart. This separation matters, because the assignment asks for imputation while the BRD forbids it for risk figures.

- **`cleaned` columns** follow the BRD: a missing value stays missing and has a reason column. Silver and Gold use only these.
- **`_imputed` columns** are for the assignment only. Never use them for FICO × LTV groups, default or loss.

### 10.1 Transformation rules (the answer to "which rules do I need?")

Confirm each rule with your results and export the table to `outputs/transformation_rules.csv`, adding the count of rows it changed.

| ID | Problem found | Transformation in Silver | Ref |
|---|---|---|---|
| T-01 | No header, nested zips | Name the columns by position; keep `source_file`, `line_no`, `release`, `vintage`, `loaded_at`, `run_id` | FR-01, DR-08 |
| T-02 | Everything is text | Amounts to `decimal(14,2)`; rates to `decimal(6,3)`; YYYYMM to the first day of the month; `remaining_months` to a signed integer; codes stay text (`01`, not 1) | CMP-04 |
| T-03 | Placeholder codes look like values | 9999, 999, 99, 9 and 000 become null, for the listed columns only, plus `<column>_missing_reason` | FR-03, AC-13 |
| T-04 | HARP loans have no DTI | Null with reason `not_applicable_harp`, not `not_available` | User guide |
| T-05 | Status mixes numbers and codes | Keep `status_code`; add `months_delinquent`, null for RA and XX | BRL-02 |
| T-06 | Source loan age restarts after a modification | Keep it as `source_loan_age`; calculate `loan_age_calc` = months from first payment + 1 | TR-04 |
| T-07 | Empty Actual Loss | Keep null, never 0; add `loss_missing_reason` = `defect_settled` or `near_cutoff` | BRD §2.5 |
| T-08 | Recoveries are negative, some expenses are negative | Keep every sign as published | BRD §2.5 |
| T-09 | Empty plan before January 2014 | `plan_available` = false before 2014, so it is never read as "no forbearance" | BRL-11 |
| T-10 | Balances rounded to $1,000 at age ≤ 6 | Keep the value; add `upb_is_rounded` | User guide |
| T-11 | 203 impossible interest rates | Set the cleaned rate to null with reason `out_of_range`; keep the raw value. Do not guess a decimal shift | VAL-05 |
| T-12 | Company names vary | Add `seller_group` and `servicer_group` from a mapping file the owner reviews; keep the original name. Never merge by similarity alone, because some names are real mergers | CAT-05 |
| T-13 | MSA is empty | Keep null with reason `not_msa_or_unknown`; do not impute | User guide |
| T-14 | VantageScore is 9999 for every loan | Leave the column out of the cleaned table and record this | Data profile |
| T-15 | Keys that could be missing, repeated or orphaned | Quarantine. The current result is 0, but the rule protects later files | FR-09 |
| T-16 | GU, PR, VI and October 2025 have no unemployment value | Left join; keep null and show "not available" | FR-08 |
| T-17 | Weekly mortgage rate | Average by calendar month. Accept dates that are not Thursday (30 weeks) | ASM-04 |

**Do not do this:** replace a missing loss with 0; remove outliers; correct status jumps; fill missing months; interpolate unemployment; use `source_loan_age` in a measure.

### 10.2 Imputation for the assignment (origination only)

| Column | Method |
|---|---|
| fico, ltv, cltv | Median of vintage × loan purpose |
| dti | Median of vintage × loan purpose, **not** for HARP loans |
| orig_rate (invalid values) | Median of vintage × original term |
| units, channel, num_borrowers, first_time_homebuyer | Mode of the vintage |
| dates | Convert; what cannot be converted becomes null (expected: 0) |

Add `<column>_imputed` and `<column>_was_imputed`. If a group has fewer than 100 valid values, use the vintage median.

### 10.3 Outputs

- `outputs/private/cleaned_v1.csv`: origination, one row per loan, 6,626,308 rows in one file with a header. This is the file the assignment requires. It is too long for Excel.
- `outputs/private/performance_cleaned_v1/`: Parquet by vintage and quarter. A CSV of 388 million rows is not practical; explain this in the report.
- Metrics after cleaning, in this form, per vintage:

| Metric | Sebelum | Sesudah (cleaned) | Sesudah (imputed) | Perubahan |
|---|---|---|---|---|
| Completeness | from section 8 | your result | your result | your result |
| Invalid rate | from section 8 | your result | your result | your result |
| Duplicate rate | 0% | your result | your result | your result |
| Category consistency | from section 8 | your result | your result | your result |
| Date validity | from section 8 | your result | your result | your result |
| Outlier rate per column | from section 8 | your result | your result | your result |

Explain the result honestly:

- Turning 9999 into null does **not** raise completeness, because the code already counted as missing.
- Setting an impossible rate to null lowers the invalid rate and lowers completeness very slightly.
- Imputation raises completeness, but adds no new information.
- The duplicate rate stays 0% because there were no duplicates.

---

## 11. Economic data

**BLS API (state unemployment)**

- `POST https://api.bls.gov/publicAPI/v2/timeseries/data/` with `seriesid`, `startyear` 2007, `endyear` 2026 and `registrationkey`.
- Series ID: `LASST` + two-digit state FIPS code + `0000000000003`. 51 series need two requests (at most 50 series and 20 years each).
- Read the key from the environment variable `BLS_API_KEY` (`.env`). Never write it to code, logs, error messages or the saved response.
- Save the response unchanged in `data/bls/` with the retrieval time. Later runs read the saved file. A new call needs `--refresh-bls`.
- Retry 3 times with growing waits. The API can return HTTP 200 with an error inside, so check the `status` field.
- Treat an empty or `-` value as missing. Expect October 2025 to be missing for all states: it is empty in the FRED file.
- Checks: 51 states; unique state and month; 0 to 100; missing months listed, never filled. Extreme values in 2020 (Nevada 30.5%) are real, so do not remove them.
- Cross-check against the FRED file: list differences. They may come from revisions.

**FRED mortgage rate (file, no API: CON-03)**

- Expected: 1,017 weeks from 2007-01-04 to 2026-06-25, 0 empty, 0 duplicate dates, values from 2.65 to 7.79, all 234 months covered.
- Freddie Mac changed the survey method on 17 November 2022. State this beside the figure.

---

## 12. Technical rules

**Environment.** Python 3.12, Java 17, PySpark 4.1.x, pyarrow, PyYAML, python-dotenv, pytest. WSL 2 is preferred; on plain Windows, writing files with Spark also needs `winutils` and `HADOOP_HOME`. The laptop has 16 GB of memory: start with `local[4]`, driver memory 6 GB and 64 shuffle partitions, all from config. WSL needs more than the 4 GB limit named in the Technical Design for the real files. Put `spark.local.dir` on a drive with free space.

**Structure**

```text
Exploration_Fix/
├── PROMPT_Data_Quality_PySpark.md
├── config/dq_config.yaml        # paths, scope, expected counts, limits
├── config/seller_mapping.csv    # reviewed by the owner
├── dq/  run.py  stage.py  schema.py  parse.py  profile.py  rules.py  tags.py
│       metrics.py  clean.py  economic.py  report.py
├── notebooks/dq_exploration.ipynb   # calls dq/, no logic of its own
├── tests/  make_fixture.py  test_*.py
├── data/       # staged Parquet, saved BLS response   (Git ignores)
├── outputs/    # summary; private/ holds loan rows     (Git ignores)
├── .env.example  .gitignore  requirements.txt  README.md
```

Clear notebook outputs before every commit, because they can contain loan rows.

**Command:** `python -m dq.run --mode fixture|pilot|full --step stage|profile|validate|metrics|clean|economic|report|all [--quarters 2007Q1,2007Q2]`

**Traps to avoid**

1. Spark 4 has ANSI mode on: `cast` stops the job on a bad value. Use `try_cast` and `try_to_timestamp`, and turn empty text into null first.
2. Performance lines often end with empty fields. Split with limit `-1`, or the field count is wrong.
3. Spark does not know the line number of a text file. `monotonically_increasing_id` is **not** a line number. Add `line_no` during staging, as shown below.
4. Never use `collect()`, `toPandas()` or Python UDFs on performance data.
5. Use decimals for money, never doubles, or the $0.00 checks fail.
6. Do not unpack 44 GB of text. Stream each file from the nested zip into compressed Parquet.
7. Write to a temporary folder and rename it when complete, so an interrupted run leaves nothing half finished. A second run replaces the same quarter.
8. Calculate as many counts as possible in one pass over performance, not one job per rule.

**Reference code.** Both snippets were run with PySpark 4.1.4 on made-up rows and gave the expected tags.

```python
# stage.py: nested zip -> Parquet with real line numbers, without unpacking to disk
import io, os, zipfile
import pyarrow as pa, pyarrow.parquet as pq

SCHEMA = pa.schema([("line_no", pa.int64()), ("raw_line", pa.string())])

def stage(outer_zip, inner_zip, member, out, batch=500_000):
    n, buf = 0, []
    with zipfile.ZipFile(outer_zip) as oz, oz.open(inner_zip) as ih, \
         zipfile.ZipFile(ih) as iz, iz.open(member) as fh, \
         pq.ParquetWriter(out + ".tmp", SCHEMA, compression="zstd") as w:
        def flush():
            w.write_table(pa.table(
                {"line_no": pa.array(range(n - len(buf) + 1, n + 1), pa.int64()),
                 "raw_line": buf}, schema=SCHEMA))
            buf.clear()
        for b in io.BufferedReader(fh, 1 << 20):
            n += 1
            buf.append(b.decode("utf-8").rstrip("\r\n"))
            if len(buf) >= batch:
                flush()
        if buf:
            flush()
    os.replace(out + ".tmp", out)
    return n   # compare with the control total
```

```python
# parse.py and tags.py: the pattern for safe typing and for error_tags
from pyspark.sql import functions as F, Window

df = (spark.read.parquet(path)
      .withColumn("a", F.split("raw_line", r"\|", -1))
      .withColumn("field_count", F.size("a")))

def field(i):                       # empty text becomes null
    return F.nullif(F.trim(F.get("a", F.lit(i))), F.lit(""))

def month(c):                       # YYYYMM -> first day of month, null if invalid
    return F.when(c.rlike(r"^\d{6}$"),
                  F.to_date(F.try_to_timestamp(F.concat(c, F.lit("01")), F.lit("yyyyMMdd"))))

# numbers:  field(2).try_cast("decimal(14,2)")
# status :  F.when(field(3).rlike(r"^\d{2}$"), field(3).try_cast("int"))

w = Window.partitionBy("loan_id").orderBy("report_month", "line_no")
# prev_status = F.lag("months_delinquent").over(w); prev_month = F.lag("report_month").over(w)

RULES = [  # (tag, condition), in rule ID order
    ("LAYOUT_MISMATCH", F.col("field_count") != 35),
    ("INVALID_NUMBER", F.col("upb_raw").isNotNull() & F.col("current_upb").isNull()),
    ("STATUS_JUMP", (F.col("report_month") == F.add_months("prev_month", 1))
                    & (F.col("months_delinquent") > F.col("prev_status") + 1)),
]
df = df.withColumn("error_tags", F.array_compact(F.array(*[
    F.when(F.coalesce(cond, F.lit(False)), F.lit(tag)) for tag, cond in RULES])))
```

---

## 13. Phases and definition of done

| Phase | Build | Done when |
|---|---|---|
| 1 | Scaffold, config, `.env.example`, fixture generator with a fixed random seed | `--mode fixture --step stage` runs; tests pass; `.env`, `data/` and `outputs/` are ignored by Git |
| 2 | Staging of nested zips, field count, line counts, manifest with checksum | Pilot rows are 302,331 and 19,455,523; every line has 31 or 35 fields; a file with one column removed is rejected |
| 3 | Typing (T-01 to T-06), column profile, Table A, Data Health Summary | Pilot matches section 9; 3 example rows per finding are in `outputs/private/` |
| 4 | Rules, `error_tags`, `max_severity`, quarantine | Every fixture row has exactly the expected tags; pilot tag counts match; rows in = clean + quarantined |
| 5 | Six metrics with numerator and denominator | A hand-calculated fixture matches |
| 6 | Cleaning, imputation in separate columns, `cleaned_v1.csv`, before/after table, `transformation_rules.csv` | Total loss is unchanged by exit code; no placeholder remains in cleaned columns; two runs are identical |
| 7 | BLS client with saved response, FRED file, checks | One call only in the test; no key in any file or log; gaps are listed |
| 8 | All 12 quarters, one at a time, then the final report | All of section 9 matches, or each difference is explained |

**Fixture: plant at least these errors.** Duplicate loan; duplicate loan-month (one identical, one different); missing loan ID; performance row without origination; file with one column removed; every placeholder code; HARP loan without DTI; status XX and RA; status jump from 01 to 03; the same jump across a missing month (must **not** be tagged `STATUS_JUMP`); balance 0 while active; rate 0 and rate 50; loss with a wrong exit code; loss that differs from its parts by $0.02; empty loss, once explained and once unexplained; negative loss; modified loan whose age restarts; row after exit; first record 13 months after the first payment; month 13 in a date; text in a number.

**Final report** (`outputs/dq_report.md`, in English with the BAGIAN headings; switch to Indonesian with `report_language: id`):

1. BAGIAN 0
2. BAGIAN A, with the health summary
3. BAGIAN B, rules with results
4. BAGIAN C, count per tag
5. BAGIAN D, metrics
6. BAGIAN E, before/after table and what it means
7. Transformation rules
8. Open decisions D1 to D9
9. Limitations: results describe loans acquired by Freddie Mac, not all US mortgages; rules show what is unusual, not why

Mark every number as Measured, and say which mode produced it (fixture, pilot or full).

At the end of each phase, report in at most 10 lines: what was built, the verification results with real numbers, what does not match, and what the owner must decide.
