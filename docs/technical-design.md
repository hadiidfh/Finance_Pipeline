# Technical Design & Implementation

> Markdown copy of [technical-design.docx](technical-design.docx), so that it can be read and searched in Git. The Word file is the original.

Portfolio project · Data engineer, finance and banking

**Purpose:** Show how the approved requirements will be built, tested, deployed and run. It combines technical requirements, solution and data architecture, High-Level Design (HLD), Low-Level Design (LLD), the technical design specification and the test and deployment plan. Every design element traces back to a requirement ID from the Requirements document.

| Starts from | Produces (release and operations) |
|---|---|
| Baselined FR, NFR, IR, DR, BRL, AC, KPI and software scope (Requirements §4–9, version 1.0 or later). | Approved design, ADRs, implementation tasks (TSK), test cases (TC) with results, a deployed system, monitoring and a runbook. Change requests back to the Requirements document when discovery requires them. |

**Three levels of design.** Each level zooms in further; do not mix them.

| Level | Answers | Main reader | Granularity | Example |
|---|---|---|---|---|
| High-Level Design (§4–5) | What are the parts, and how do they connect? | Architect, lead engineer, technical stakeholder | Components, flows, technology choices | "Airflow starts the producer, then Spark builds Bronze, Silver and Gold, then the export feeds Power BI." |
| Low-Level Design (§6) | How does each part work inside? | The engineer who builds it | Tables, columns, logic, error paths | "fact_default takes the first month with 90 or more days late, or exit code 02, 03 or 09." |
| Implementation Design (§7–9) | How do we build, test, ship and run it? | Development and operations team | Repository, conventions, pipeline, tests, schedules | "A tagged version that passed CI is deployed to the Linux server by a runner." |

**Table of contents**

1. Document Information [M]
1. Technical Overview [M · Design]
1. Technical Requirements [M · Design]
1. High-Level Design (HLD) [M · Design]
1. Data Architecture [M · Design]
1. Low-Level Design (LLD) [M · Design]
1. Implementation Design [M · Build]
1. Testing Strategy [M · Build]
1. Deployment & Operations [M · Build]
1. Technical Decisions & Trade-offs [M · Design]
1. Technical Traceability Matrix [M · Build]
1. Implementation Roadmap [M]
1. Design and Build Completion Checklist [M]

## 1. Document Information [M]

| Field | Entry |
|---|---|
| Project name / ID | Credit Risk Analytic |
| Document owner | Fajri Hadiid Abdani, Data Engineer |
| Contributors / reviewers | No other person. An AI assistant (Claude) drafted this version from the owner's requirements and decisions. |
| Version / Status | 1.0 / Approved (design baseline) |
| Date | 2026-12-31 |
| Depends on | Requirements v1.1 (Business Requirements & Scope, approved 2026-12-31) |
| Approver(s) | Fajri Hadiid Abdani (the only real approver), approved 2026-12-31. No independent reviewer. |

**Change log**

| Version | Date | Author | Change summary | CR / ADR ID |
|---|---|---|---|---|
| 0.1 | 2026-12-31 | Fajri Hadiid Abdani | Initial draft from Requirements v1.0 and the owner's stack decisions | ADR-01 to ADR-09 |
| 0.2 | 2026-12-31 | Fajri Hadiid Abdani | Economic sources follow Requirements v1.1: unemployment from the BLS API, mortgage rate from a FRED file downloaded by hand | CR-01; ADR-10 |
| 0.3 | 2026-12-31 | Fajri Hadiid Abdani | Develop on the laptop, deploy to a Linux virtual machine; the VPS is dropped. Rules for duplicates and failed conversions added to CMP-04 | ADR-06, ADR-11 |
| 1.0 | 2026-12-31 | Fajri Hadiid Abdani | Design baseline approved by the owner, including TR-04, TR-05, the CMP-04 quarantine rules and ADR-11. Run times, exact versions and data counts stay open until the build | ADR-01 to ADR-11 |

## 2. Technical Overview [M · Design]

| Item | Entry |
|---|---|
| Project context | Monitor delinquency, default and realized loss for sampled Freddie Mac mortgages, vintages 2007, 2015 and 2020 (Requirements §2.1) |
| Business solution reference | SOL-01: a repeatable batch process that checks data, records default and loss events, and publishes aggregate risk measures (Requirements §2.4) |
| Requirements reference | Requirements v1.1: FR-01 to FR-18, NFR-01 to NFR-05, IR-01 to IR-03, DR-01 to DR-10, BRL-01 to BRL-18 |
| Technical objectives | Deliver every Must requirement developed on Windows and deployed through CI/CD to a Linux virtual machine on the same 16 GB laptop, at about 6 working hours a week |

**Design principles**

| Principle | What it means in this project |
|---|---|
| Batch, not real time | Kafka carries files month by month, and Spark reads what is available and stops. Real-time processing stays out of scope (Requirements §9.1). |
| Clean in Silver, decide in Gold | Silver only types, cleans and quarantines data. Every business rule (BRL) is applied in Gold with Spark SQL. |
| Safe to rerun | The same files can be processed again without duplicates and with identical results (NFR-02). |
| Checked at every boundary | A blocking check stops the run before anything is published (§6.10). |
| Every figure is traceable | Each row keeps its source file and line; each published measure keeps its run identifier (FR-10). |
| Real data stays private | Real data exists only in the virtual machine and its private backup, both under the owner's control. Development, GitHub and CI use made-up data only (NFR-03). |

## 3. Technical Requirements [M · Design]

| TR ID | Category | Technical requirement | Derived from | Verification |
|---|---|---|---|---|
| TR-01 | Functional | Reject a loan file if any line has a field count different from the published layout, before a message is sent | FR-02, DR-03 | TC-12 |
| TR-02 | Integration | Send each source line unchanged as one Kafka message, keyed by vintage, file type and line number, one reporting month at a time | FR-01, IR-01 | TC-11, TC-37 |
| TR-03 | Data | Load Bronze by inserting only message keys not yet present, so a resent message is never stored twice | FR-01, NFR-02 | TC-21, TC-37 |
| TR-04 | Data | Calculate loan age from the first payment month and the reporting month. Do not use the source Loan Age field, because it restarts after a loan modification | BRL-05, BRL-15 | TC-41 |
| TR-05 | Data | Show the cumulative default curve only up to the last loan age that every loan in the vintage could have reached by the data cut-off | BR-02, FR-07 | TC-02 |
| TR-06 | Infrastructure | Run the full pipeline in a Linux virtual machine with at most 11 GB of the laptop's 16 GB memory. Development containers and Power BI are closed during a full run | Owner decision | TC-38 |
| TR-07 | Infrastructure | Deploy only a version that passed CI. After each deployment, run a short test with made-up data in a separate storage area; if it fails, start the previous version again | Owner decision | TC-39, TC-44 |
| TR-08 | Security | Allow only SSH with keys into the virtual machine, from the laptop only; reach Airflow through an SSH tunnel; keep keys outside the repository | NFR-03, DR-09 | TC-22 |
| TR-09 | Performance | Record start, end and row counts for every task, so the run-time limit can be set from the first full run | NFR-01, ASM-06 | TC-31 |
| TR-10 | Data | Allow only one Spark driver to write to a Delta table at a time | NFR-02 | Design review |
| TR-11 | Integration | Call the BLS API only when no saved response exists or the owner asks for a new one. Save every response unchanged with its retrieval time; runs read the saved files | IR-02, NFR-02 | TC-35, TC-43 |
| TR-13 | Infrastructure | Keep the server setup as scripts, so a new virtual machine can be built the same way; services start again by themselves after a restart | Owner decision | TC-45 |
| TR-12 | Security | Read the BLS key from the environment; never write it to code, logs or saved responses | NFR-03 | TC-22 |

## 4. High-Level Design (HLD) [M · Design]

### 4.1 Solution architecture overview

A batch pipeline in three data layers (Medallion: Bronze, Silver, Gold). A Python producer checks the Freddie Mac files and replays them into Kafka one reporting month at a time. Spark reads the available messages, stores the unchanged lines in Bronze, cleans them in Silver with PySpark, and applies all business rules in Gold with Spark SQL. Gold is a star schema stored as Delta tables on S3-compatible storage. Airflow orders the steps, and Power BI reads an export. Batch fits because the MVP uses one fixed release (DR-05). Kafka is not needed to move files once; it is used to simulate monthly delivery and to learn the tool (ADR-01).

### 4.2 Architecture diagram

![image](diagrams/image1.png)

![image](diagrams/image2.png)

In the container diagram, one dotted line stands for Airflow starting every step. The diagram sources are kept in docs/diagrams/ in the repository.

### 4.3 Major components and responsibilities

| CMP ID | Component | Responsibility | Technology | Inputs | Outputs | Linked requirements |
|---|---|---|---|---|---|---|
| CMP-01 | Validator and producer | Check layout and line count; send lines to Kafka month by month | Python | Freddie Mac files | Kafka messages; file manifest | FR-01, FR-02, IR-01 |
| CMP-02 | Message broker | Hold messages between producer and loader | Apache Kafka, one broker | Messages | Topics loan.origination, loan.performance | FR-01 |
| CMP-03 | Bronze loader | Fetch BLS data once; store unchanged loan lines and economic data with source, release, vintage and load time | Python, PySpark | Topics; BLS API; FRED CSV | Bronze tables | FR-01, IR-02, IR-03, DR-08 |
| CMP-04 | Silver transformation | Split and type fields, turn placeholder codes into missing values with a reason, quarantine bad records | PySpark (DataFrame) | Bronze tables | Silver tables; quarantine | FR-03, FR-09 |
| CMP-05 | Gold transformation | Build the star schema and apply BRL-01 to BRL-17 | Spark SQL | Silver tables | Facts, dimensions, measures | FR-04 to FR-08, FR-11 to FR-17 |
| CMP-06 | Checks and run records | Run quality and reconciliation checks; log every run | PySpark | All layers | Ops tables | FR-09, FR-10, NFR-04 |
| CMP-07 | Public filter and export | Apply BRL-18; write Parquet files for Power BI | Spark SQL, Python | Gold measures | Private and public exports | FR-10, FR-18 |
| CMP-08 | Storage | Keep raw files and Delta tables | SeaweedFS (S3 interface), Delta Lake | Files, tables | Files, tables | DR-04, DR-07, DR-09 |
| CMP-09 | Orchestrator | Start, order and retry tasks | Apache Airflow | Manual trigger | Task runs | NFR-02, NFR-04 |
| CMP-10 | Report | Show measures, definitions and run details | Power BI Desktop | Parquet export | Report pages | PC-01 to PC-05, NFR-05 |
| CMP-11 | CI/CD and server | Test every change; deploy tested versions to the Linux server | GitHub Actions, self-hosted runner, Docker, Ubuntu Server | Repository | Test results; running services | NFR-03, NFR-04 |

### 4.4 System boundaries [O]

| Inside the system (we build and run) | Outside the system (we depend on) |
|---|---|
| CMP-01 to CMP-11 | Freddie Mac and FRED websites, BLS API, GitHub, Windows and Power BI Desktop |

### 4.5 External integrations (technical view) [O]

| IR ID | Protocol and network path | Authentication | Failure handling |
|---|---|---|---|
| IR-01 | HTTPS download by hand from the Freddie Mac site; files copied to a private folder | Owner's registered account; never automated | Download again; the run does not start until all six files are present |
| IR-02 | HTTPS POST to the BLS Public Data API, version 2. 51 series need two requests (up to 50 series and 20 years each) | Free registration key from the .env file | Retry 3 times with growing waits; stop if the daily limit is reached. Runs use the saved response |
| IR-03 | HTTPS download of one CSV file by hand from the FRED site; the API is not used (CON-03) | None | Download again; the run does not start until the file is present |

### 4.6 Data flow (high level)

1. The owner places the six loan files and the FRED file in the raw area, fetches the BLS data once, and starts the Airflow run for one vintage or for all.
1. CMP-01 checks the layout, records line counts in the manifest and sends lines to Kafka by reporting month, oldest first.
1. CMP-03 reads the available messages into Bronze and stops. Rows in Bronze must equal lines in the file.
1. CMP-04 builds Silver; failing records go to quarantine with a reason. CMP-06 runs the blocking checks.
1. CMP-05 builds dimensions, facts and measures in Gold; CMP-06 reconciles totals.
1. CMP-07 creates the public version and exports both versions. The owner refreshes Power BI.
### 4.7 Technology stack

| Layer | Choice | Reason or ADR |
|---|---|---|
| Language | Python 3.12, SQL | Team skills; supported by Spark and Airflow |
| Ingestion | Apache Kafka 4.x, one broker | ADR-01 |
| Processing | Apache Spark 4.1.x (PySpark in Silver, Spark SQL in Gold), Java 17 | Owner decision; ADR-04 |
| Storage | SeaweedFS (S3 interface) with Delta Lake 4.3.x | ADR-02, ADR-03. Delta 4.3 supports Spark 4.0 and 4.1. |
| Orchestration | Apache Airflow 3.4.x | ADR-07 |
| Serving / BI | Parquet export, Power BI Desktop | ADR-08 |
| Hosting / infrastructure | Docker on an Ubuntu Server (LTS) virtual machine on the owner's laptop | ADR-06 |
| CI/CD | GitHub Actions, private repository; self-hosted runner on the server | ADR-11 |
| Monitoring | Airflow task view and ops tables | Enough for one operator |

Exact patch versions are pinned in TSK-01 after the components have been started together once.

### 4.8 Infrastructure architecture [O]

| Environment | Purpose | Hosting | Data used | Who has access |
|---|---|---|---|---|
| Development | Write code; run unit and SQL tests; start only the services needed | Windows laptop with WSL 2, small containers | Made-up data only | Owner |
| CI | Lint and all automated tests on every pull request | GitHub-hosted runner, 8 GB | Made-up data only | Owner |
| Production | Run the full pipeline | Ubuntu Server virtual machine, 10 to 11 GB memory, about 80 GB disk | Real data; made-up data for the test after deployment, kept apart | Owner, by SSH |

### 4.9 Architecture decision log

| ADR ID | Title | Status (Proposed / Accepted / Superseded) | Date | Linked requirements |
|---|---|---|---|---|
| ADR-01 | Batch processing with monthly replay through Kafka | Accepted | 2026-12-31 | FR-01, DR-05, IR-01 |
| ADR-02 | Medallion layers on Delta Lake | Accepted | 2026-12-31 | FR-01, FR-09, DR-08, NFR-02 |
| ADR-03 | SeaweedFS instead of AWS S3 | Accepted | 2026-12-31 | DR-07, DR-09, NFR-03 |
| ADR-04 | Business rules only in Gold | Accepted | 2026-12-31 | FR-04 to FR-17 |
| ADR-05 | Star schema with stored measures | Accepted | 2026-12-31 | PC-01 to PC-04, FR-10 |
| ADR-06 | Develop on Windows, deploy to a Linux virtual machine | Accepted | 2026-12-31 | NFR-03, DR-04, DR-09 |
| ADR-07 | Airflow with manual start | Accepted | 2026-12-31 | NFR-02, NFR-04, DR-05 |
| ADR-08 | Power BI reads a Parquet export | Accepted | 2026-12-31 | PC-01 to PC-05, FR-18 |
| ADR-09 | Checks written in PySpark | Accepted | 2026-12-31 | FR-09, CTL-01 to CTL-04 |
| ADR-10 | BLS API for unemployment, FRED file for the mortgage rate | Accepted | 2026-12-31 | IR-02, IR-03, CON-03, NFR-02 |
| ADR-11 | Deploy with a self-hosted runner | Accepted | 2026-12-31 | NFR-03, NFR-04 |

## 5. Data Architecture [M · Design]

### 5.1 Source systems and extraction

| Source (Requirements §8.1) | Extraction method | Load pattern (Full / Incremental / CDC) | Change detection | Schedule | Landing location |
|---|---|---|---|---|---|
| Freddie Mac origination sample | Download by hand | Full file, once per vintage | File checksum in the manifest | Once | raw/freddie_mac/release=48/vintage=YYYY/ |
| Freddie Mac performance sample | Download by hand | Full file, replayed by reporting month | File checksum in the manifest | Once | raw/freddie_mac/release=48/vintage=YYYY/ |
| State unemployment (BLS) | BLS API, seasonally adjusted, series LASST + state code + 0000000000003 | Full, 2007 to 2026 | Checksum and retrieval time in the manifest | Once | raw/bls/unemployment/ |
| 30-year mortgage rate (FRED) | Download CSV by hand | Full | File checksum in the manifest | Once | raw/fred/mortgage_rate/ |

### 5.2 Data ingestion approach

Batch. The producer groups performance lines by reporting month and sends the oldest month first; the original line text and line number travel with every message. Spark uses Structured Streaming with the "available now" trigger: it reads everything waiting in the topic, records its position and stops. This gives safe restarts without running a continuous stream. Economic data is small and is read directly from the raw area, without Kafka (ADR-01). The BLS API is called once and its response is saved unchanged, because BLS revises past values and a new call could change the results (ADR-10).

### 5.3 Data storage architecture

| Store | Type | What it holds | Retention |
|---|---|---|---|
| raw area | SeaweedFS bucket | Original files, unchanged | 12 months after the first MVP release (DR-07) |
| Kafka topics | Broker disk | Messages in transit | 7 days; the raw files remain the source of truth |
| bronze, silver, gold, ops | Delta tables on SeaweedFS | Tables of each layer (§5.6) | Same as the raw area |
| export folder | Parquet files on the server, copied to Windows over SSH | Private and public measures | Replaced by each successful run |

### 5.4 Processing architecture [O]

Extract, load, then transform. All computation runs in Spark in local mode on the server, inside the same container image that Airflow uses. PySpark DataFrames are used for Bronze and Silver; Gold uses Spark SQL files, one per target table.

### 5.5 Data serving and consumption

| Consumer | Access path | Dataset(s) | Freshness SLA |
|---|---|---|---|
| Manager, analyst (personas) | Power BI Desktop, private report | Private measures and dimensions | After each run; cut-off 30 June 2026 |
| Auditor (persona) | Power BI data quality page; ops tables | run_log, dq_result, source_manifest | After each run |
| People shown the portfolio | Public report or screenshots | Public measures only (BRL-18) | After each release review (CTL-05) |

### 5.6 Data layers and responsibilities

| Layer | Responsibility | Example objects | Access | Retention |
|---|---|---|---|---|
| Raw | Exact copy of downloaded files | sample_orig_2007.txt | Owner only | 12 months after first MVP release |
| Bronze | One row per source line, unchanged, with source, line number, release, vintage, load time and run | bronze.loan_performance_raw | Owner only | As raw |
| Silver | Typed, cleaned, one row per record; no business rules | silver.loan_performance, silver.quarantine | Owner only | As raw |
| Gold | Star schema, business rules, measures | gold.fact_default, gold.agg_default_curve | Owner; measures through the private report | As raw |
| Gold public | Measures with small values hidden | gold.pub_default_curve | May be shared after review | As raw |
| Ops | Run log, manifest, check results | ops.run_log, ops.dq_result | Owner; summary in the report | As raw |

### 5.7 Data lifecycle [O]

| Stage | Trigger | What happens |
|---|---|---|
| Ingest | Manual start | Files checked, sent and stored in Bronze |
| Transform | Bronze row counts match | Silver rebuilt for the selected vintages, then Gold |
| Serve | Blocking checks pass | Exports replaced; the previous export stays if a check fails |
| Archive | Not used | N/A: one fixed release |
| Delete | 12 months after first MVP release | Raw files, tables and exports with loan-level data deleted; deletion recorded in the run log |

### 5.8 Data governance considerations

| Topic | Approach | Linked DR |
|---|---|---|
| Ownership | Publishers own source data; STK-01 owns all derived tables | DR-02 |
| Lineage | Every Bronze and Silver row keeps source file, line number and run; every measure keeps a run identifier that leads to the manifest | DR-08 |
| Classification and privacy | Raw, Bronze, Silver and loan-level Gold are private. Only gold.pub_ tables may be shared, after review | DR-10 |
| Access control | Storage reachable only inside the server, with separate keys for the pipeline and for reading; server login by SSH key | DR-09 |

## 6. Low-Level Design (LLD) [M · Design]

### 6.1 Detailed component design

Kafka (CMP-02), storage (CMP-08) and CI/CD (CMP-11) are configured, not coded; their settings are in §4.7, §5.3 and §9.

| Item | CMP-01: Validator and producer |
|---|---|
| Purpose | Check loan files and send their lines to Kafka |
| Inputs | Origination and performance file for one vintage; expected field count |
| Outputs | Messages; one manifest row per file and reporting month |
| Processing steps | 1. Calculate checksum and line count. 2. Compare the field count of every line with the layout; reject the file on any difference. 3. Group performance lines by reporting month. 4. Send lines oldest month first with key, file name, line number, release and run. 5. Wait for broker confirmation and store sent counts. |
| Interfaces | Command: produce --vintage 2007 --run-id … |
| Configuration parameters | release, vintages, expected_columns, topic names |
| Dependencies | CMP-02, CMP-08 |
| Failure modes | File missing, wrong layout, broker unavailable |

| Item | CMP-03: Bronze loader |
|---|---|
| Purpose | Store source lines unchanged |
| Inputs | Kafka topics; BLS API; FRED CSV file |
| Outputs | bronze.loan_origination_raw, bronze.loan_performance_raw, bronze.bls_unemployment_raw, bronze.fred_mortgage_raw |
| Processing steps | 1. Read all available messages. 2. Insert keys not yet in the table. 3. Fetch BLS data if no saved response exists, and save it unchanged. 4. Load the BLS and FRED files. 5. Compare row counts with the manifest. |
| Interfaces | Bronze tables |
| Configuration parameters | checkpoint path, topic names |
| Dependencies | CMP-01, CMP-02, CMP-08 |
| Failure modes | Counts differ from the manifest; storage unavailable |

| Item | CMP-04: Silver transformation |
|---|---|
| Purpose | Turn raw lines into typed, clean records |
| Inputs | Bronze tables |
| Outputs | Silver tables; silver.quarantine |
| Processing steps | 1. Split each line and name the fields. 2. Convert dates, amounts and numbers. 3. Replace placeholder codes with missing values and store the reason. 4. Convert the status code to months delinquent; XX and RA stay codes. 5. Quarantine records with a missing key or a value that cannot be converted. 6. For identical duplicates keep one and quarantine the copies; for duplicates that differ, quarantine all. 7. Quarantine performance records whose loan has no clean origination record. |
| Interfaces | Silver tables |
| Configuration parameters | column mapping file, placeholder code list |
| Dependencies | CMP-03 |
| Failure modes | Unknown code value; conversion failure |

| Item | CMP-05: Gold transformation |
|---|---|
| Purpose | Apply business rules and build the data model |
| Inputs | Silver tables |
| Outputs | Dimensions, facts and measures |
| Processing steps | 1. Build dimensions. 2. Build facts. 3. Build measures from facts. 4. Add run identifier, denominator and low-observations mark to every measure. Each target has one SQL file. |
| Interfaces | Gold tables |
| Configuration parameters | cut-off month, limits 100 and 10 loans, COVID-19 period dates |
| Dependencies | CMP-04, blocking checks |
| Failure modes | Totals do not reconcile |

| Item | CMP-06: Checks and run records |
|---|---|
| Purpose | Prove that data is complete and correct |
| Inputs | Tables of every layer |
| Outputs | ops.dq_result, ops.reconciliation_result, ops.run_log |
| Processing steps | 1. Run the checks for the layer. 2. Store result, count and severity. 3. Fail the task if a blocking check fails. |
| Interfaces | Function: run_checks(layer, run_id) |
| Configuration parameters | thresholds file (ASM-05) |
| Dependencies | CMP-03 to CMP-05 |
| Failure modes | A check cannot run: treated as failed |

| Item | CMP-07: Public filter and export |
|---|---|
| Purpose | Create a version that is safe to share, and export both versions |
| Inputs | Gold measures |
| Outputs | gold.pub_ tables; Parquet folders private/ and public/ |
| Processing steps | 1. Hide values under BRL-18. 2. If a hidden value could be calculated from a total, hide the next smallest value too. 3. Test that no hidden value can be derived. 4. Write to a temporary folder, then replace the old export. |
| Interfaces | Export folders read by Power BI |
| Configuration parameters | limit of 10 loans |
| Dependencies | CMP-05, CMP-06 |
| Failure modes | A hidden value can be derived: public export stops |

| Item | CMP-09: Orchestrator |
|---|---|
| Purpose | Run tasks in the right order |
| Inputs | Manual start with vintages and run mode |
| Outputs | Task runs and logs |
| Processing steps | See the task table in §6.6. |
| Interfaces | Airflow page, opened through an SSH tunnel |
| Configuration parameters | vintages, run mode (full or measures only) |
| Dependencies | All components |
| Failure modes | Task failure after retries; not enough memory |

| Item | CMP-10: Report |
|---|---|
| Purpose | Show measures to users |
| Inputs | Parquet exports |
| Outputs | Pages: Portfolio, Default, Loss, Forbearance, State and economy, Data quality |
| Processing steps | 1. Import dimensions and measures. 2. Show stored rates; do not recalculate them. 3. Show release, cut-off, definitions and run identifier on every page. |
| Interfaces | Power BI file, kept private |
| Configuration parameters | export folder path |
| Dependencies | CMP-07 |
| Failure modes | Export missing or older than the last run |

### 6.2 Data model and entity relationships

| Entity | Description | Key | Relationships |
|---|---|---|---|
| Loan | One mortgage in a vintage | loan_id | Has many monthly records; at most 1 default; at most 1 loss |
| Monthly record | Status of one loan in one reporting month | loan_id, report_month | Belongs to 1 loan and 1 month |
| Default | First month a loan meets BRL-01 | loan_id | Belongs to 1 loan; has 1 outcome |
| Loss | Actual Loss recorded when a loan ends | loan_id | Belongs to 1 loan; main total or code 15 |
| Segment | FICO × LTV group at origination (BRL-08) | segment_key | Has many loans |
| State-month | Economic values for one state and month | state_key, month_key | Matched to loans by state and month |

![image](diagrams/image3.png)

### 6.3 Database schema and table definitions

| Table | Layer | Grain (one row per…) | Primary key | Load strategy | Partitioning / indexes |
|---|---|---|---|---|---|
| bronze.loan_origination_raw | Bronze | Source line | record_key | Insert new keys | vintage |
| bronze.loan_performance_raw | Bronze | Source line | record_key | Insert new keys | vintage |
| bronze.bls_unemployment_raw | Bronze | Series and month as received | series_id, year, period, retrieved_at | Replace by file | — |
| bronze.fred_mortgage_raw | Bronze | Source line | source_file, line_no | Replace by file | — |
| silver.loan_origination | Silver | Loan | loan_id | Replace by vintage | vintage |
| silver.loan_performance | Silver | Loan and month | loan_id, report_month | Replace by vintage | vintage |
| silver.state_unemployment | Silver | State and month | state_code, month | Replace | — |
| silver.mortgage_rate_week | Silver | Week | week_date | Replace | — |
| silver.quarantine | Silver | Rejected record | record_key, rule_id | Replace by vintage | vintage |
| gold.dim_loan, dim_segment, dim_state, dim_month, dim_exit_code | Gold | One member | …_key | Replace | — |
| gold.fact_loan_month | Gold | Loan and month | loan_key, month_key | Replace by vintage | vintage |
| gold.fact_default | Gold | Defaulted loan | loan_key | Replace by vintage | vintage |
| gold.fact_loss | Gold | Loan with a loss value and code 02, 03, 09 or 15 | loan_key | Replace by vintage | vintage |
| gold.fact_exit | Gold | Loan, ended or not | loan_key | Replace by vintage | vintage |
| gold.fact_state_economy_month | Gold | State and month | state_key, month_key | Replace | — |
| gold.agg_delinquency_month | Gold | Vintage and month | vintage, month_key | Replace | — |
| gold.agg_default_curve | Gold | Vintage, segment, loan age | vintage, segment_key, loan_age | Replace | — |
| gold.agg_loss_segment | Gold | Vintage, segment, loss type | vintage, segment_key, loss_type | Replace | — |
| gold.agg_exit | Gold | Vintage and exit code | vintage, exit_code | Replace | — |
| gold.agg_default_outcome | Gold | Vintage, default year, outcome | vintage, default_year, outcome | Replace | — |
| gold.agg_forbearance_year | Gold | Vintage, year, forbearance group | vintage, year, forbearance_group | Replace | — |
| gold.agg_state_month | Gold | State and month, all three vintages | state_key, month_key | Replace | — |
| gold.pub_… | Gold public | As the private measure | As the private measure | Replace | — |
| ops.source_manifest | Ops | File, reporting month and run | run_id, source_file, report_month | Append | — |
| ops.run_log, ops.dq_result, ops.reconciliation_result | Ops | Task, check or control per run | run_id, task / check | Append | — |

**Column definitions: silver.loan_performance (main columns)**

| Column | Type | Nullable | Description | Source / derivation | Rule |
|---|---|---|---|---|---|
| loan_id | string | No | Loan identifier | Loan Identifier | Unique with report_month |
| report_month | date | No | First day of the reporting month | Period | Not null |
| status_code | string | No | Status as published | Current Loan Delinquency Status | Number, XX or RA |
| months_delinquent | int | Yes | Status as a number; empty for XX and RA | Converted from status_code | BRL-02 |
| exit_code | string | Yes | Reason the loan ended; empty while active | Zero Balance Code | 01, 02, 03, 09, 15, 16 or 96 |
| assistance_plan | string | Yes | F, R, T or empty | Borrower Assistance Plan | Filled from January 2014 |
| current_upb | decimal(14,2) | Yes | Balance in the month | Current Actual UPB | Zero or more |
| removal_upb | decimal(14,2) | Yes | Balance just before the loan ended | Zero Balance Removal UPB | Only with an exit code |
| actual_loss | decimal(14,2) | Yes | Published loss; positive is a loss | Actual Loss | Codes 02, 03, 09, 15 only |
| source_loan_age | int | Yes | Published age, kept for comparison only | Loan Age | Not used in measures (TR-04) |
| source_file, line_no, release, vintage, loaded_at, run_id | various | No | Origin of the record | Bronze | DR-08 |

**Column definitions: gold.fact_default**

| Column | Type | Nullable | Description | Source / derivation | Rule |
|---|---|---|---|---|---|
| loan_key | bigint | No | Link to dim_loan | dim_loan | Unique: at most one default (AC-14) |
| default_month | date | No | First month that meets BRL-01 | silver.loan_performance | BRL-01 |
| default_year | int | No | Year used in yearly figures | default_month | BRL-13 |
| default_loan_age | int | No | Months from first payment month, first month = 1 | default_month, first_payment_month | TR-04 |
| forbearance_group | string | No | During, outside or not available | assistance_plan in default_month | BRL-11 |
| outcome | string | No | State of the default at the cut-off | Last record of the loan | BRL-16 |
| led_to_loss | boolean | No | Qualifying loss above zero | fact_loss | BRL-17 |
| run_id | string | No | Run that created the row | Run parameter | FR-10 |

**Columns shared by every gold.agg_ table**

| Column | Type | Nullable | Description | Source / derivation | Rule |
|---|---|---|---|---|---|
| numerator | decimal(18,2) | No | Loans, balance or loss counted | Facts | — |
| denominator | decimal(18,2) | No | Loans or balance divided by | Facts | BRL-04, BRL-14, BRL-15 |
| loans_behind | int | No | Number of loans behind the denominator | Facts | BRL-10, BRL-18 |
| value | decimal(18,6) | Yes | Rate, average or total | numerator ÷ denominator | Empty if denominator is 0 |
| low_observations | boolean | No | True below 100 loans | loans_behind | BRL-10 |
| run_id, release, data_cut_off | string, date | No | Origin of the measure | Run parameters | FR-10, NFR-05 |

### 6.4 Data contracts

| Contract | Producer | Consumer | Schema and version | Guarantees | On breach |
|---|---|---|---|---|---|
| Origination sample file | Freddie Mac | CMP-01 | Release 48; 31 fields, to be verified on load (ASM-09) | 50,000 distinct loans per vintage | Reject file; run stops |
| Performance sample file | Freddie Mac | CMP-01 | Release 48; 35 fields, to be verified on load (ASM-09) | One row per loan and month; cut-off 30 June 2026 | Reject file; run stops |
| Kafka message | CMP-01 | CMP-03 | v1: key, unchanged line, file, line number, release, vintage, run | Key is unique per source line | Load fails if counts differ from the manifest |
| BLS response | BLS | CMP-03 | JSON: series, year, period, value, footnotes | 51 seasonally adjusted state series | Missing series or months listed, never filled |
| FRED mortgage file | FRED | CMP-03 | CSV: date and value | Weekly rate | Run does not start without the file |
| Silver tables | CMP-04 | CMP-05 | v1, §6.3 | All blocking checks passed | Gold does not start |
| Parquet exports | CMP-07 | CMP-10 | v1, §6.3 | Written only after a complete, checked run | Previous export stays |

### 6.5 Transformation logic

| Target | Source(s) | Logic summary | Business rule | Requirement |
|---|---|---|---|---|
| silver.loan_origination, silver.loan_performance | Bronze | Name and type fields; placeholder codes to missing values with a reason; quarantine bad records | BRL-02 (code conversion only) | FR-03, FR-09 |
| dim_loan, dim_segment | silver.loan_origination | Place each loan in one of six FICO × LTV groups; missing FICO or LTV goes to Unknown. Classic FICO is used, not VantageScore | BRL-08 | FR-07 |
| dim_month | Calendar | Mark March 2020 to October 2023 as the COVID-19 policy period | BRL-12 | FR-14 |
| fact_default | Silver loan tables | First month with 90+ or exit code 02, 03 or 09; add forbearance group and outcome | BRL-01, BRL-09, BRL-11, BRL-16 | FR-04, FR-11, FR-17 |
| fact_loss | Silver loan tables | One row per loan with a loss value. Codes 02, 03 and 09 are type "main"; code 15 is type "code 15" | BRL-03, BRL-17 | FR-05 |
| fact_exit | Silver loan tables | Last exit code, or "not ended" | BRL-16 | FR-16 |
| agg_delinquency_month | fact_loan_month | Count and sum 30+ and 90+; divide by active loans without XX and RA | BRL-02, BRL-14 | FR-06 |
| agg_default_curve | fact_default, dim_loan | Loans defaulted up to each age ÷ original loans, for each segment and for All; stop at the last complete age (TR-05) | BRL-05, BRL-15 | FR-07 |
| agg_loss_segment | fact_loss, dim_loan | Total loss, average loss and severity; count loans without a loss value | BRL-03, BRL-04 | FR-05, FR-07, FR-15 |
| agg_forbearance_year | fact_loan_month, fact_default, fact_loss | Loans in forbearance by calendar year; defaults, defaults that led to a loss and net loss by default year and forbearance group | BRL-11, BRL-13, BRL-17 | FR-11, FR-12 |
| agg_state_month | fact_loan_month, fact_state_economy_month | Delinquency by property state and month; left join to unemployment and to the monthly average of the weekly mortgage rate | BRL-10, BRL-14 | FR-08, FR-13 |
| agg_exit, agg_default_outcome | fact_exit, fact_default | Counts by exit code; counts by outcome and default year | BRL-13, BRL-16 | FR-16, FR-17 |
| pub_ tables | agg_ tables | Hide small values, then protect totals | BRL-18 | FR-18 |

The two queries below were tried on a few made-up loans in Spark 4.0.1 while this draft was written. They returned the expected BRL-03 and BRL-14 examples. This is a drafting check, not project evidence (§8.4). They use loan_id and silver tables for readability; the final files use the Gold keys.

```sql
-- fact_default: one row per defaulted loan (BRL-01, BRL-11, BRL-16)
WITH events AS (
  SELECT loan_id, MIN(report_month) AS default_month
  FROM silver.loan_performance
  WHERE months_delinquent >= 3 OR exit_code IN ('02', '03', '09')
  GROUP BY loan_id
),
last_record AS (
  SELECT * FROM (
    SELECT p.*,
           ROW_NUMBER() OVER (
             PARTITION BY loan_id ORDER BY report_month DESC) AS rn
    FROM silver.loan_performance p
  ) WHERE rn = 1
)
SELECT e.loan_id, o.vintage, e.default_month,
       YEAR(e.default_month) AS default_year,
       CAST(MONTHS_BETWEEN(e.default_month, o.first_payment_month)
            AS INT) + 1 AS default_loan_age,
       CASE WHEN e.default_month < DATE'2014-01-01' THEN 'not available'
            WHEN d.assistance_plan = 'F' THEN 'during forbearance'
            ELSE 'outside forbearance' END AS forbearance_group,
       CASE WHEN l.exit_code IN ('02', '03', '09') AND l.actual_loss IS NOT NULL
              THEN 'ended with a qualifying loss'
            WHEN l.exit_code IN ('02', '03', '09')
              THEN 'ended, loss not available'
            WHEN l.exit_code = '15' THEN 'sold (code 15)'
            WHEN l.exit_code IS NOT NULL THEN 'ended with another code'
            WHEN l.status_code = 'RA' THEN 'unresolved: RA'
            WHEN l.status_code = 'XX' THEN 'unresolved: XX'
            WHEN l.months_delinquent = 0 THEN 'recovered and still active'
            ELSE 'unresolved: still delinquent' END AS outcome
FROM events e
JOIN silver.loan_origination o ON o.loan_id = e.loan_id
JOIN silver.loan_performance d
  ON d.loan_id = e.loan_id AND d.report_month = e.default_month
JOIN last_record l ON l.loan_id = e.loan_id
```

```sql
-- agg_delinquency_month: one row per vintage and month (BRL-02, BRL-10, BRL-14)
WITH counts AS (
  SELECT o.vintage, p.report_month,
         COUNT(*) AS active_loans,
         SUM(p.current_upb) AS active_balance,
         COUNT(p.months_delinquent) AS denominator_loans,
         COUNT_IF(p.months_delinquent >= 1) AS loans_30_plus,
         COUNT_IF(p.months_delinquent >= 3) AS loans_90_plus,
         COUNT_IF(p.status_code = 'XX') AS loans_xx,
         COUNT_IF(p.status_code = 'RA') AS loans_ra
  FROM silver.loan_performance p
  JOIN silver.loan_origination o ON o.loan_id = p.loan_id
  WHERE p.exit_code IS NULL
  GROUP BY o.vintage, p.report_month
)
SELECT *,
       loans_30_plus / NULLIF(denominator_loans, 0) AS rate_30_plus,
       loans_90_plus / NULLIF(denominator_loans, 0) AS rate_90_plus,
       denominator_loans < 100 AS low_observations
FROM counts
```

### 6.6 Processing logic and pipeline dependencies

| Task | Depends on | Trigger | Idempotency approach | Expected runtime |
|---|---|---|---|---|
| check_files | — | Manual start | Read-only | To be measured |
| produce_messages | check_files | Upstream success | Same key for the same line | To be measured |
| load_bronze | produce_messages | Upstream success | Insert new keys only | To be measured |
| fetch_bls | check_files | No saved response, or owner asks | Saved response is reused | To be measured |
| load_economic | fetch_bls | Upstream success | Replace by file | To be measured |
| build_silver | load_bronze, load_economic | Row counts match | Replace selected vintages | To be measured |
| check_silver | build_silver | Upstream success | Read-only; results appended per run | To be measured |
| build_dimensions, build_facts | check_silver | No blocking failure | Replace | To be measured |
| build_measures | build_facts | Upstream success | Replace | To be measured |
| check_gold | build_measures | Upstream success | Read-only; results appended per run | To be measured |
| build_public | check_gold | No blocking failure | Replace | To be measured |
| export_parquet | build_public | No derivable hidden value | Write to a temporary folder, then swap | To be measured |
| close_run | All tasks | Always, also after a failure | One final status per run | To be measured |

### 6.7 API specifications [O]

| Endpoint | Method | Purpose | Request | Response | Auth | Errors |
|---|---|---|---|---|---|---|
| N/A | N/A | The MVP has no API; users read the report | N/A | N/A | N/A | N/A |

### 6.8 Error handling

| Error type | Detection | Handling | Alert |
|---|---|---|---|
| Source file missing | check_files | Stop before anything is sent | Red task in Airflow |
| Layout differs from the published layout | Field count on every line | Reject the file; no partial result | Red task in Airflow |
| Bronze count differs from the manifest | load_bronze | Stop; rerun after the cause is found | Red task in Airflow |
| Blocking quality check fails | check_silver, check_gold | Stop before publishing; previous export stays | Red task; reason in ops.dq_result |
| Hidden public value can be derived | build_public | Stop the public export; private export is not replaced either | Red task in Airflow |
| Broker or storage not reachable | Connection error | Retry 3 times with growing waits | Only if all retries fail |
| Out of memory | Spark or container stops | Rerun one vintage at a time; lower the number of parallel tasks | Red task in Airflow |

### 6.9 Logging

Each task writes one structured (JSON) line at start and end: run_id, task, vintage, rows_in, rows_out, duration, status and error. The same facts are stored in ops.run_log. Logs never contain source lines, loan identifiers or keys. Airflow log files are kept 90 days; run records are kept as long as the raw files (NFR-04).

### 6.10 Data validation and quality controls

| Check | Layer | Rule | Severity (Block / Warn) | Quality rule | Tool |
|---|---|---|---|---|---|
| dq_key_present | Silver | Loan identifier and reporting month are present | Block if not all are quarantined | Completeness | PySpark |
| dq_loan_count | Bronze | 50,000 distinct loans per vintage | Block | Completeness | PySpark |
| dq_unique_records | Silver | One origination record per loan; one performance record per loan and month | Block if not all are quarantined | Uniqueness | PySpark |
| dq_field_count | Raw | Field count matches the layout | Block | Validity | Python |
| dq_has_origination | Silver | Every performance record has an origination record | Block if not all are quarantined | Consistency | PySpark |
| dq_loss_code | Silver | No loss value outside codes 02, 03, 09 and 15 | Warn | Validity | PySpark |
| dq_exit_last | Silver | The exit record is the last record of the loan | Warn | Consistency | PySpark |
| dq_status_step | Silver | Status rises by at most one step a month | Warn; limit set after profiling (ASM-05) | Consistency | PySpark |
| dq_loss_parts | Silver | Loss components add up to Actual Loss | Warn; tolerance set after profiling (ASM-05) | Consistency | PySpark |
| dq_known_codes | Silver | Status, exit and plan codes are in the published lists | Warn | Validity | PySpark |
| dq_manual_default | Gold | 20 defaults checked by hand against source records | Before release | Accuracy | By hand |

### 6.11 Reconciliation controls

| Control | Compares | Tolerance | Frequency | Action on mismatch | Requirement control |
|---|---|---|---|---|---|
| File completeness | Lines in file vs messages sent vs rows in Bronze | 0 | Every run | Block | CTL-01 |
| Record coverage | Bronze rows vs Silver rows plus quarantined rows | 0 | Every run | Block | CTL-02 |
| Loss integrity | Actual Loss in Silver by code vs fact_loss, main and code 15 | $0.00 | Every run | Block | CTL-03 |
| Layout | Field count of each line vs published layout | 0 | Every run | Block | CTL-04 |
| Group totals | Sum of segments, including Unknown, vs vintage total | 0 loans; $0.00 | Every run | Block | CTL-03 |
| Default totals | Three forbearance groups, and all outcomes, vs all defaults | 0 | Every run | Block | CTL-02 |
| Public review | Public export vs BRL-07 and BRL-18; terms checked for changes | 0 open points | Before each release | Do not release | CTL-05 |

### 6.12 Retry and recovery

| Scenario | Retry policy | Recovery procedure |
|---|---|---|
| Connection to broker or storage fails | 3 retries, growing waits | Automatic |
| Run stops halfway | — | Start the run again; finished loads are not duplicated |
| Kafka data lost | — | Create the topics again and resend from the raw files |
| A business rule changes | — | Update the requirement, SQL and tests; run in "measures only" mode from Silver |
| Storage lost | — | Restore raw files from the private backup and rerun everything |
| New version fails after deployment | — | The runner starts the previous version again (TR-07) |
| Server lost or damaged | — | Build a new virtual machine with the setup scripts, restore raw files, deploy, rerun |

## 7. Implementation Design [M · Build]

### 7.1 Development environment

| Item | Choice |
|---|---|
| Runtime and versions | Python 3.12, Java 17, Spark 4.1.x, Delta Lake 4.3.x, Kafka 4.x, Airflow 3.4.x, SeaweedFS (current stable) |
| Local setup | Development: Windows with WSL 2, limited to 4 GB; the virtual machine is off. Server: Airflow 4 GB, Spark 4 GB, Kafka, SeaweedFS and Ubuntu together 2 to 3 GB |
| Sample data | Made-up loan files in the published layout, created by a script (§8.2) |
| Tools | VS Code, ruff, sqlfluff, pytest, pre-commit with a secret scan, Power BI Desktop |

### 7.2 Repository structure and folder organization

```text
credit-risk-analytic/
├── README.md                 # problem, role, result, how to run
├── compose.yaml              # services, shared by all environments
├── compose.dev.yaml          # laptop: small limits
├── compose.prod.yaml         # server: full limits, restart policy
├── infra/                    # server setup, backup and rollback scripts
├── docs/
│   ├── requirements-and-scope.docx
│   ├── technical-design.docx
│   ├── decision-log.md
│   └── diagrams/
├── src/
│   ├── producer/             # CMP-01
│   ├── bronze/               # CMP-03
│   ├── silver/               # CMP-04
│   ├── checks/               # CMP-06
│   ├── export/               # CMP-07
│   └── common/               # settings, logging, Spark session
├── sql/
│   ├── gold/                 # CMP-05, one file per table
│   └── public/               # CMP-07
├── dags/                     # CMP-09
├── config/                   # settings per environment, no keys
├── tests/
│   ├── unit/
│   ├── integration/
│   └── data/                 # made-up data only
├── evidence/                 # results without loan-level data
└── .github/workflows/        # CMP-11
```

### 7.3 Module responsibilities [O]

| Module / folder | Responsibility | Component |
|---|---|---|
| src/producer | Check files, send messages, write the manifest | CMP-01 |
| src/bronze | Fetch BLS data; load Kafka topics, BLS and FRED files | CMP-03 |
| src/silver | Type, clean and quarantine | CMP-04 |
| sql/gold | Dimensions, facts and measures | CMP-05 |
| src/checks | Quality checks, reconciliation, run records | CMP-06 |
| src/export, sql/public | Public filter and Parquet export | CMP-07 |
| dags | One DAG with parameters | CMP-09 |

### 7.4 Coding conventions [O]

| Area | Convention |
|---|---|
| Naming | snake_case; dim_, fact_, agg_, pub_ prefixes; one SQL file per Gold table |
| Formatting and linting | ruff for Python, sqlfluff for Spark SQL; run before commit and in CI |
| Code quality | Type hints; no paths, dates or limits written in code; no business rule in Silver |
| Version control | One branch per task, e.g. feature/TSK-07-silver; commit messages name the TSK |
| Documentation | Each SQL file starts with its grain and the BRL it applies |

### 7.5 Configuration management

One YAML file per environment (dev, ci, prod) for settings that are not secret: paths, topic names, memory, vintages, release, cut-off and business limits. One environment variable selects the file. The same container image runs everywhere. Storage is reached through an S3 address in this file, so AWS S3 can replace SeaweedFS later without changing the transformation code.

### 7.6 Secrets management

Development uses a local .env file that Git ignores, without the BLS key. On the server, keys (including the BLS key) are in a file that only the service user can read; they are entered by hand once and never pass through GitHub. CI needs no real keys, because it uses made-up data. The server accepts SSH keys only, and daily work uses a user without root rights. The runner has its own user; because it may start containers, it is treated as trusted and accepts jobs from this private repository only. A secret scan runs before each commit and in CI. Keys are replaced at once if they may have been exposed.

### 7.7 Development workflow [O]

1. Pick a task and create a branch named after it.
1. Build it with tests; run linters and tests locally.
1. Open a pull request that names the TSK and requirement IDs.
1. CI runs the tests. The owner reviews the change again, with a pause after writing it, because there is no second reviewer.
1. Merge to main, tag a version and start the deployment as described in §9.2.
**Definition of done:** tests pass in CI, checks are defined, the SQL or code names its BRL, documents and the traceability matrix are updated, and evidence is saved.

### 7.8 Implementation sequence

| TSK ID | Task | Component | Depends on | Estimate | Linked requirement |
|---|---|---|---|---|---|
| TSK-01 | Repository, Docker Compose, settings, pinned versions, compatibility test | All | — | 8 h | TR-08, TR-10 |
| TSK-02 | Generator for made-up loan and economic files | CMP-01 | TSK-01 | 6 h | NFR-03 |
| TSK-03 | CI: lint, tests and secret scan | CMP-11 | TSK-01 | 5 h | NFR-03 |
| TSK-04 | Download data; verify layout and profile it | CMP-01 | DEP-01 to DEP-03 | 5 h | IR-01 to IR-03, ASM-09 |
| TSK-05 | Validator, manifest and Kafka producer | CMP-01, CMP-02 | TSK-02, TSK-04 | 7 h | FR-01, FR-02 |
| TSK-06 | Bronze loader | CMP-03, CMP-08 | TSK-05 | 6 h | FR-01, DR-08 |
| TSK-07 | Silver tables and quarantine | CMP-04 | TSK-06 | 8 h | FR-03, FR-09 |
| TSK-08 | Quality checks, reconciliation, run log | CMP-06 | TSK-07 | 8 h | FR-09, NFR-04 |
| TSK-09 | Dimensions, fact_loan_month, fact_default | CMP-05 | TSK-08 | 8 h | FR-04, FR-11, FR-14 |
| TSK-10 | Delinquency and default curve measures | CMP-05 | TSK-09 | 6 h | FR-06, FR-07 |
| TSK-11 | Airflow DAG | CMP-09 | TSK-10, TSK-20 | 5 h | NFR-02 |
| TSK-12 | Export and first Power BI page | CMP-07, CMP-10 | TSK-10 | 4 h | PC-01, FR-10 |
| TSK-13 | Load 2015 and 2020; set limits from data | All | TSK-11, TSK-12 | 4 h | ASM-05, ASM-06, NFR-01 |
| TSK-14 | Loss, severity and exit measures | CMP-05 | TSK-13 | 7 h | FR-05, FR-15, FR-16 |
| TSK-15 | Forbearance and default outcome measures | CMP-05 | TSK-14 | 7 h | FR-12, FR-17 |
| TSK-16 | BLS fetch, economic tables and state-month measure | CMP-03 to CMP-05 | TSK-13 | 7 h | FR-08 |
| TSK-17 | Low-observations mark, public filter, exports | CMP-05, CMP-07 | TSK-15, TSK-16 | 6 h | FR-13, FR-18 |
| TSK-18 | Remaining Power BI pages | CMP-10 | TSK-17 | 8 h | PC-01 to PC-05, NFR-05 |
| TSK-19 | Hand checks and recalculation | CMP-06 | TSK-17 | 6 h | AC-01, AC-05, AC-14 |
| TSK-20 | Server: Ubuntu, users, SSH, firewall, Docker, runner, deployment, rollback, memory test | CMP-11 | TSK-03 | 12 h | TR-06 to TR-08, TR-13 |
| TSK-21 | Restore test, evidence, README, runbook | All | TSK-18, TSK-19 | 5 h | NFR-04, DR-07 |

## 8. Testing Strategy [M · Build]

### 8.1 Test levels

| Level | What it proves | Scope | Tool | Owner | When it runs | Exit criterion |
|---|---|---|---|---|---|---|
| Unit | Functions work in isolation | Field parsing, code conversion, month grouping | pytest | Owner | Every commit | 100% pass |
| SQL rule tests | Each BRL gives its documented example | Gold and public SQL on small made-up tables | pytest with local Spark | Owner | Every pull request | 100% pass |
| Integration | Components work together | Producer → Kafka → Bronze → Silver | pytest with containers | Owner | Every pull request | 100% pass |
| Data quality | Data meets Requirements §8.3 | Every layer | CMP-06 | Owner | Every run | No blocking failure |
| End-to-end | Journeys J-01 and J-02 work | Whole pipeline and report | Scripted run plus hand check | Owner | Before release | Both journeys pass |
| Performance | Run time and memory fit | Full data on the server | Run log | Owner | Before release | Limit from ASM-06 met |
| User acceptance | The owner accepts the MVP | AC-01 to AC-37 | Hand check | Owner; no independent user | Before release | All Must criteria pass |

### 8.2 Test data

All automated tests use made-up files in the published layout. A script with a fixed random seed creates them, so every run gets the same data. Hand checks use the real data on the server, and only counts and totals are saved as evidence.

Problems planted on purpose: a duplicate record, a missing loan identifier, a performance record without an origination record, a file with one column removed, all placeholder codes, status XX and RA, a status jump from 01 to 03, a default sold under code 15, a default in 2020 with its loss in 2022, a loss below zero, a modified loan whose published age restarts, and groups of exactly 9, 10, 99 and 100 loans.

### 8.3 Test cases and expected results

| TC ID | Level | Description | Linked AC / requirement | Steps (summary) | Expected result | Actual result | Status |
|---|---|---|---|---|---|---|---|
| TC-01 | Integration | Delinquency matches an independent recalculation | AC-01 / FR-06 | Recalculate one month per vintage outside the pipeline | Exact match for 3 months |  | Not run |
| TC-02 | SQL rule | Default is compared at age 60 for vintages and groups | AC-02 / FR-07 | Read curve at age 60 | Value for 3 vintages and every group; no age beyond the complete range |  | Not run |
| TC-03 | SQL rule | Group losses add up | AC-03 / FR-05 | Sum groups | Equal to vintage total; loans without a value counted apart |  | Not run |
| TC-04 | End-to-end | State view shows all three values | AC-04 / FR-08 | Open one covered state and month | Delinquency, unemployment and mortgage rate shown |  | Not run |
| TC-05 | End-to-end | Five figures traced (J-02) | AC-05 / FR-10 | Follow run ID to source; rerun | All five reproduced exactly |  | Not run |
| TC-06 | End-to-end | Portfolio page | AC-06 / PC-01 | Select vintage and month | Active loans, balance, both rates, XX and RA shown |  | Not run |
| TC-07 | End-to-end | Default page (J-01) | AC-07 / PC-02 | Compare vintages and groups | Rates at 60, original loans, definition, unresolved shown |  | Not run |
| TC-08 | End-to-end | Loss page | AC-08 / PC-03 | Select a group | All six values and mark shown |  | Not run |
| TC-09 | End-to-end | State and economy page | AC-09 / PC-04 | Select state and month | Values shown together, with mark if needed |  | Not run |
| TC-10 | End-to-end | Data quality page | AC-10 / PC-05 | Open the run of a figure | Release, files, time and checks shown |  | Not run |
| TC-11 | Integration | All lines are loaded | AC-11 / FR-01 | Load each vintage | Rows equal lines; 50,000 distinct loans |  | Not run |
| TC-12 | Integration | Wrong layout is rejected | AC-12 / FR-02 | Send file with one column removed | File rejected; nothing sent |  | Not run |
| TC-13 | Unit | Placeholder codes | AC-13 / FR-03 | Transform file with all codes | No code left as a value; flag counts equal |  | Not run |
| TC-14 | SQL rule + hand | One default per loan | AC-14 / FR-04 | Test duplicates; check 20 loans by hand | No loan with two events; 20 of 20 agree |  | Not run |
| TC-15 | SQL rule | Loss totals by type | AC-15 / FR-05 | Compare with source by exit code | Main and code 15 totals equal the source |  | Not run |
| TC-16 | SQL rule | Delinquency denominator | AC-16 / FR-06 | Run BRL-14 example | 7.18%; counts add up |  | Not run |
| TC-17 | SQL rule | Groups and fixed denominator | AC-17 / FR-07 | Sum groups; compare denominators | Equal to total; same at every age |  | Not run |
| TC-18 | Integration | Economic data match | AC-18 / FR-08 | Count before and after join | Same number; unmatched states listed |  | Not run |
| TC-19 | Integration | Duplicate is quarantined | AC-19 / FR-09 | Add a duplicate | Quarantined with reason |  | Not run |
| TC-20 | Integration | Measures carry a run ID | AC-20 / FR-10 | Check all agg_ tables | Every run ID leads to source files |  | Not run |
| TC-21 | Integration | Repeat run | AC-21 / NFR-02 | Run the same files twice | Same row counts and total loss |  | Not run |
| TC-22 | Release review | No private content is public | AC-22 / NFR-03 | Scan repository, image and public export | No loan-level data, no keys |  | Not run |
| TC-23 | SQL rule | Forbearance split | AC-23 / BR-06 | Read yearly view | Three groups with three values each |  | Not run |
| TC-24 | Integration | Forbearance count | AC-24 / FR-11 | Compare plan F count with source | Equal; before 2014 "not available" |  | Not run |
| TC-25 | SQL rule | Yearly figures | AC-25 / FR-12 | Default 2020, loss 2022 | Reported under 2020; groups add up |  | Not run |
| TC-26 | SQL rule | Low-observations mark | AC-26 / FR-13 | 99 and 100 loans | Mark for 99 only; nothing removed |  | Not run |
| TC-27 | SQL rule | COVID-19 policy period | AC-27 / FR-14 | Test four boundary months | Only March 2020 and October 2023 inside |  | Not run |
| TC-28 | SQL rule | Average loss and severity | AC-28 / FR-15 | Run BRL-04 example; add loan without value | $20,000 and 13.33%; unchanged |  | Not run |
| TC-29 | SQL rule | Exit counts | AC-29 / FR-16 | Sum exit codes and not ended | Equal to all loans in the vintage |  | Not run |
| TC-30 | SQL rule | Default outcomes | AC-30 / FR-17 | Default in May, code 15 in December | May default, "sold (code 15)"; outcomes add up |  | Not run |
| TC-31 | Performance | Full run time | AC-31 / NFR-01 | Time one full run | Within the ASM-06 limit |  | Not run |
| TC-32 | Integration | Run records exist | AC-32 / NFR-04 | List runs behind published figures | Run record and check results for each |  | Not run |
| TC-33 | End-to-end | Every view explains itself | AC-33 / NFR-05 | Open every page | Release, cut-off and definitions shown |  | Not run |
| TC-34 | Integration | Loan files received | AC-34 / IR-01 | Read six files | All readable, Release 48 |  | Not run |
| TC-35 | Integration | BLS data received | AC-35 / IR-02 | Read all 51 series | Months covered; gaps and retrieval date listed |  | Not run |
| TC-36 | SQL rule | Public filter | AC-36 / FR-18 | 9 and 10 loans; try to derive hidden values | Hidden for 9 only; none derivable; private unchanged |  | Not run |
| TC-37 | Integration | Resent messages | TR-02, TR-03 | Send the same file twice | Bronze row count unchanged |  | Not run |
| TC-38 | Performance | Server memory | TR-06 | Full run of the largest vintage | No container stopped for memory |  | Not run |
| TC-39 | Integration | Deployment | TR-07 | Deploy a tagged version from GitHub Actions | Test run on the server finishes with made-up data; real tables unchanged |  | Not run |
| TC-40 | Recovery | Restore | DR-07 | Restore raw files; rerun one vintage | Same totals as before |  | Not run |
| TC-41 | SQL rule | Loan age after modification | TR-04 | Loan whose published age restarts | Calculated age continues |  | Not run |
| TC-42 | Integration | FRED mortgage file received | AC-37 / IR-03 | Read the file | Weeks covered; gaps listed |  | Not run |
| TC-43 | Integration | Saved BLS response is reused | TR-11 | Run twice with a stand-in for the API | One call only; same results |  | Not run |
| TC-44 | Recovery | Rollback | TR-07 | Deploy a version that fails on purpose | Previous version runs again |  | Not run |
| TC-45 | Recovery | Server restart | TR-13 | Restart the virtual machine | All services start again; data unchanged |  | Not run |

### 8.4 Results and evidence [M · Build]

| Result | Command or link | Actual value and basis | Linked test | Date and commit |
|---|---|---|---|---|
| No results yet | — | The system has not been built. Results are added here only after real runs, each marked Measured, Simulated or Assumed. | — | — |

## 9. Deployment & Operations [M · Build]

### 9.1 Deployment architecture [O]

One container image holds Python, Java, Spark, Delta Lake and the pipeline code. On the server, Docker Compose starts this image with Airflow, plus Kafka and SeaweedFS. A systemd service starts everything after a restart. The server is an Ubuntu virtual machine on the owner's laptop, used like a remote server: no desktop, access by SSH only. It cannot be reached from the internet and must be described that way: deployed to a Linux server on a virtual machine, not to the cloud. Development containers and the server are not run at full size at the same time, because the laptop has 16 GB of memory.

![image](diagrams/image4.png)

### 9.2 CI/CD approach

| Stage | Trigger | Steps | Gate |
|---|---|---|---|
| Continuous integration | Pull request | On a GitHub-hosted runner: lint, secret scan, unit tests, SQL rule tests, integration tests on made-up data | All pass |
| Release | Version tag on main | Check that CI passed for this commit; write release notes | CI passed |
| Deploy to the server | Started by hand in GitHub Actions, with the version tag | On the self-hosted runner: get the tagged code, build the image on the server, start the services, run the test with made-up data | Test passes; otherwise the previous version is started again |

### 9.3 Scheduling and orchestration

| Job | Schedule (with time zone) | Trigger type | SLA | Owner |
|---|---|---|---|---|
| credit_risk_pipeline (server) | Manual start; no schedule, because the release is fixed (Asia/Jakarta time) | Manual, with vintages and run mode | Run-time limit: ASM-06 | STK-01 |
| deployment_test (server) | After each deployment | GitHub Actions | None | STK-01 |

### 9.4 Monitoring and observability

| Signal | Metric | Threshold | Where shown |
|---|---|---|---|
| Pipeline health | Status and duration per task | Any failure; duration over the ASM-06 limit | Airflow; data quality page |
| Data freshness | Release and cut-off of the export | Not Release 48 or not 30 June 2026 | Every report page |
| Data quality | KPI-01: critical checks passed | Below 100% | Data quality page |
| Data quality | Quarantined records by reason | Any increase between runs of the same files | Data quality page |
| Business KPI | KPI-03 and KPI-04: vintages loaded, vintages with all measures | Below 3 of 3 | Data quality page |
| Business KPI | KPI-05: loan-months matched to economic data | Below 100% where a series exists | Data quality page |

### 9.5 Alerting [O]

| Alert | Condition | Severity | Channel | Responder | Runbook step |
|---|---|---|---|---|---|
| Run failed | A task fails after its retries | High | Airflow task view; no chat or e-mail in the MVP | STK-01 | §6.8, §6.12 |
| Warning check failed | A warning check is above its limit | Medium | Data quality page | STK-01 | §6.10 |

### 9.6 Operational ownership [O]

| Area | Owner | Backup | Support hours |
|---|---|---|---|
| Pipeline and infrastructure | STK-01 | None | No fixed hours |
| Business rules (BRL changes) | STK-01, through a new Requirements version | None | No fixed hours |
| User support | N/A: personas only | N/A | N/A |

### 9.7 Maintenance and recovery [O]

| Activity | Frequency | Procedure |
|---|---|---|
| Ubuntu security updates | Weekly while the project is active | Automatic security updates; restart planned by the owner |
| Backup of raw files and restore test | After download; restore tested before release | Encrypted copy on a private external drive; TC-40 |
| Dependency and security updates | Monthly while the project is active | Update versions in a branch; all tests must pass |
| Reprocess one vintage | As needed | Start the run for that vintage |
| Business rule change | As needed | New Requirements version, then SQL and tests; rerun in "measures only" mode |
| Check of Freddie Mac terms | Before each public release | CTL-05 |

## 10. Technical Decisions & Trade-offs [M · Design]

**ADR-01: Batch processing with monthly replay through Kafka**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Freddie Mac publishes files, and the MVP uses one fixed release. The owner wants Kafka in the stack. Real time is out of scope. |
| Linked requirements | FR-01, DR-05, IR-01 |
| Evaluation criteria | Meets FR-01; stays within scope; learning value; effort |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Replay by month through Kafka, read in batch | Uses Kafka as a buffer; shows monthly delivery; safe restarts | More parts to run than reading a file | High |
| Read files directly with Spark | Simplest; fewest failures | No Kafka experience shown | Medium |
| Continuous streaming | Shows real-time skills | Sources do not stream; needs a scope change | Low |

| Field | Entry |
|---|---|
| Decision | Replay by month through Kafka, read in batch |
| Rationale | Meets every requirement and the owner's learning goal without changing the approved scope. The honest reason for Kafka is simulation and learning, not need. |
| Trade-offs accepted | More memory and more code than direct file reading |
| Revisit when | Memory is not enough on the server, or a later phase adds regular releases |

**ADR-02: Medallion layers on Delta Lake**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Raw lines must stay unchanged, bad records must be kept, and reruns must give the same result. |
| Linked requirements | FR-01, FR-09, DR-08, NFR-02 |
| Evaluation criteria | Traceability; safe reruns; clear responsibility per layer |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Bronze, Silver, Gold on Delta Lake | Each layer has one job; tables change in one step; history available | Three copies of the data | High |
| Two layers (raw and marts) | Less storage and code | Cleaning and business rules are mixed | Medium |
| Plain Parquet files | No extra library | A failed write can leave half a table | Low |

| Field | Entry |
|---|---|
| Decision | Bronze, Silver, Gold on Delta Lake |
| Rationale | Matches FR-01 (unchanged load), FR-09 (quarantine) and the BRL rules one to one |
| Trade-offs accepted | More storage; Delta and Spark versions must match |
| Revisit when | Storage on the server becomes too small |

**ADR-03: SeaweedFS instead of AWS S3**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | The first stack named AWS S3, but the owner wants no cloud cost. Real data must stay private. |
| Linked requirements | DR-07, DR-09, NFR-03 |
| Evaluation criteria | No cost; S3 interface; maintained; runs on 16 GB |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| SeaweedFS on the server | Free, open source, active; same S3 interface | One more service to run; needs a compatibility test with Spark | High |
| AWS S3 | Managed; widely known | Possible cost; real data leaves the laptop | Medium |
| MinIO community edition | Well known | No longer maintained in 2026 | Low |
| Plain folder | Simplest | Shows no S3 experience | Medium |

| Field | Entry |
|---|---|
| Decision | SeaweedFS on the server |
| Rationale | Meets the cost and privacy needs, and the S3 address can be changed later |
| Trade-offs accepted | No managed backup. Spark's S3 change detection may have to be switched off; tested in TSK-01 |
| Revisit when | The compatibility test fails (use a plain folder), or AWS cost becomes acceptable |

**ADR-04: Business rules only in Gold**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Rules such as default and loss could be applied in Silver or Gold. The owner wants PySpark in Silver and Spark SQL in Gold. |
| Linked requirements | FR-04 to FR-17 |
| Evaluation criteria | Easy to explain; easy to test; rules in one place |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| All rules in Gold | One place for every BRL; SQL is readable for reviewers | Gold queries are longer | High |
| Some rules in Silver | Shorter Gold queries | Rules spread over two languages | Medium |
| All rules in PySpark | One language | Does not follow the owner's decision | Low |

| Field | Entry |
|---|---|
| Decision | All rules in Gold |
| Rationale | A rule change touches one SQL file and does not reload data |
| Trade-offs accepted | Some facts are read more than once |
| Revisit when | A Gold query is too slow on the full data |

**ADR-05: Star schema with stored measures**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Users compare measures by vintage, group, state and month. Power BI works well with facts and dimensions. |
| Linked requirements | PC-01 to PC-04, FR-10 |
| Evaluation criteria | Fits the questions; clear grain; size in Power BI |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Star schema plus stored measures | Clear grain; small import; one definition per rate | More tables to build | High |
| One wide table | Few joins | Repeats data; unclear grain | Low |
| Star schema, rates calculated in Power BI | Flexible | Definitions live in two places; marks may be wrong | Medium |

| Field | Entry |
|---|---|
| Decision | Star schema plus stored measures |
| Rationale | Rates are calculated once, in tested SQL, and carry their run identifier |
| Trade-offs accepted | A new breakdown needs a new measure table |
| Revisit when | Users need free combinations of filters |

**ADR-06: Develop on Windows, deploy to a Linux virtual machine**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | The owner wants to show Linux, deployment and CI/CD skills with a pipeline that runs on a server. The available VPS has 1 GB of memory; the laptop has 16 GB. Real data must stay private. |
| Linked requirements | NFR-03, DR-04, DR-09 |
| Evaluation criteria | Runs the whole pipeline; real data stays under the owner's control; shows Linux and deployment; cost |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Linux virtual machine on the laptop | Whole pipeline including Airflow; real data allowed; no cost | Not reachable from the internet; uses most of the laptop memory | High |
| Current VPS, 1 GB | Reachable at any time | Too small for Spark and Kafka | Low |
| Larger VPS, 8 GB or more | Real remote server | Monthly cost; made-up data only | Medium |
| Free cloud machine | Real remote server, no cost | Limits were cut in 2026 and may change; ARM processor; made-up data only | Medium |

| Field | Entry |
|---|---|
| Decision | Linux virtual machine on the laptop |
| Rationale | The only free option that runs everything with real data and still needs real server work |
| Trade-offs accepted | People cannot open it themselves; shown with a recording, screenshots and CI history |
| Revisit when | After the MVP: repeat the deployment on a cloud machine with made-up data |

**ADR-07: Airflow with manual start**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | One fixed release means there is nothing new to load on a schedule. |
| Linked requirements | NFR-02, NFR-04, DR-05 |
| Evaluation criteria | Order, retries and history; matches the source; owner skills |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Airflow, manual start | Shows tasks, retries and history; no pointless runs | Uses about 4 GB of memory | High |
| Airflow, daily schedule | Looks like production | Repeats the same result every day | Low |
| Shell script | Very light | No task history or retries | Medium |

| Field | Entry |
|---|---|
| Decision | Airflow, manual start |
| Rationale | Gives control and evidence for each run and stays honest about the data |
| Trade-offs accepted | Heavy for one pipeline |
| Revisit when | A later phase loads new releases |

**ADR-08: Power BI reads a Parquet export**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Power BI Desktop runs on Windows. The tables are Delta files behind an S3 interface. |
| Linked requirements | PC-01 to PC-05, FR-18 |
| Evaluation criteria | Works offline; simple; separates private and public |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Parquet export to a folder | No extra server; clear separation of versions | Refresh by hand | High |
| Spark SQL server | Live tables | Another service using memory | Medium |
| Load into a database | Common pattern | Another store to run and secure | Medium |

| Field | Entry |
|---|---|
| Decision | Parquet export to a folder |
| Rationale | Lowest effort and memory, and the report opens without the pipeline |
| Trade-offs accepted | The export is one more copy to protect |
| Revisit when | The report must be shared online |

**ADR-09: Checks written in PySpark**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Requirements §8.3 has nine automated rules. Results must be stored for each run. |
| Linked requirements | FR-09, CTL-01 to CTL-04 |
| Evaluation criteria | Effort; stored results; easy to explain |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Own PySpark checks | Small; results in the wanted form; no extra library | Must be tested like other code | High |
| Quality framework | Ready-made reports | More to learn and configure | Medium |
| Table constraints only | Very simple | Cannot quarantine or explain | Low |

| Field | Entry |
|---|---|
| Decision | Own PySpark checks |
| Rationale | Nine rules do not justify a framework |
| Trade-offs accepted | No ready-made documentation of checks |
| Revisit when | The number of rules grows a lot |

**ADR-10: BLS API for unemployment, FRED file for the mortgage rate**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | Both series are available from FRED, but FRED terms do not allow API content to be stored without written consent. The pipeline must keep its sources for 12 months and give the same result again. |
| Linked requirements | IR-02, IR-03, CON-03, NFR-02 |
| Evaluation criteria | Right to store the data; repeatable results; API experience |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| BLS API and a FRED file by hand | BLS data is in the public domain; the first publisher is used; shows API skills | Two sources; the FRED terms on storing a download are unclear | High |
| FRED API for both | One source, one format | Storing the content needs written consent | Low |
| FRED files by hand for both | Simple | Unclear terms for both series; no API | Medium |
| BLS API and the Freddie Mac rate archive | Both from the first publisher | Terms of the archive not yet read | Medium |

| Field | Entry |
|---|---|
| Decision | BLS API and a FRED file by hand |
| Rationale | The larger data set can be stored without doubt, and the owner chose to keep FRED for the mortgage rate |
| Trade-offs accepted | RSK-10 stays open for the mortgage rate file |
| Revisit when | FRED gives written consent, or its terms change |

**ADR-11: Deploy with a self-hosted runner**

| Field | Entry |
|---|---|
| Status / date | Accepted / 2026-12-31 |
| Context | GitHub cannot open a connection to a virtual machine behind a home network. The free plan has no approval step for deployments in a private repository. |
| Linked requirements | NFR-03, NFR-04 |
| Evaluation criteria | No open ports; repeatable; keys stay on the server |

| Option | Advantages | Disadvantages | Fit to criteria |
|---|---|---|---|
| Self-hosted runner on the server | The server fetches jobs itself; no open ports; no minutes used | The runner must be kept updated; it may start containers | High |
| Open SSH to the internet | Common with a VPS | Exposes the laptop network | Low |
| Copy files by hand | No setup | Not CI/CD; easy to make mistakes | Low |

| Field | Entry |
|---|---|
| Decision | Self-hosted runner on the server |
| Rationale | Works without opening the network. Tests of pull requests still run on GitHub machines, so untested code never reaches the server |
| Trade-offs accepted | The laptop and virtual machine must be on during a deployment |
| Revisit when | The server moves to the cloud |

## 11. Technical Traceability Matrix [M · Build]

| Software requirement | Technical requirement | Component(s) | ADR | Implementation task(s) | Test case(s) | Status |
|---|---|---|---|---|---|---|
| FR-01 | TR-02, TR-03 | CMP-01, CMP-02, CMP-03 | ADR-01, ADR-02 | TSK-05, TSK-06 | TC-11, TC-37 | Designed |
| FR-02 | TR-01 | CMP-01 | — | TSK-05 | TC-12 | Designed |
| FR-03 | — | CMP-04 | ADR-04 | TSK-07 | TC-13 | Designed |
| FR-04 | — | CMP-05 | ADR-04 | TSK-09, TSK-19 | TC-14 | Designed |
| FR-05 | — | CMP-05 | ADR-04 | TSK-14 | TC-03, TC-15 | Designed |
| FR-06 | — | CMP-05 | ADR-05 | TSK-10, TSK-19 | TC-01, TC-06, TC-16 | Designed |
| FR-07 | TR-04, TR-05 | CMP-05 | ADR-05 | TSK-10, TSK-14 | TC-02, TC-07, TC-17, TC-41 | Designed |
| FR-08 | — | CMP-03, CMP-05 | ADR-05 | TSK-16 | TC-04, TC-09, TC-18 | Designed |
| FR-09 | — | CMP-04, CMP-06 | ADR-09 | TSK-07, TSK-08 | TC-19 | Designed |
| FR-10 | — | CMP-06, CMP-07 | ADR-05 | TSK-08, TSK-12, TSK-19 | TC-05, TC-10, TC-20 | Designed |
| FR-11 | — | CMP-05 | ADR-04 | TSK-09 | TC-24 | Designed |
| FR-12 | — | CMP-05 | ADR-04 | TSK-15 | TC-23, TC-25 | Designed |
| FR-13 | — | CMP-05 | ADR-05 | TSK-17 | TC-26 | Designed |
| FR-14 | — | CMP-05 | — | TSK-09 | TC-27 | Designed |
| FR-15 | — | CMP-05 | ADR-04 | TSK-14 | TC-08, TC-28 | Designed |
| FR-16 | — | CMP-05 | ADR-04 | TSK-14 | TC-29 | Designed |
| FR-17 | — | CMP-05 | ADR-04 | TSK-15 | TC-07, TC-30 | Designed |
| FR-18 | — | CMP-07 | ADR-08 | TSK-17 | TC-36 | Designed |
| NFR-01 | TR-06, TR-09 | CMP-06, CMP-09, CMP-11 | ADR-06 | TSK-13, TSK-20 | TC-31, TC-38 | Designed |
| NFR-02 | TR-03, TR-10 | CMP-03 to CMP-05, CMP-09 | ADR-02, ADR-07 | TSK-06, TSK-11 | TC-21, TC-37 | Designed |
| NFR-03 | TR-07, TR-08 | CMP-08, CMP-11 | ADR-03, ADR-06, ADR-11 | TSK-02, TSK-03, TSK-20 | TC-22, TC-39 | Designed |
| NFR-04 | TR-09, TR-13 | CMP-06, CMP-09, CMP-11 | ADR-07, ADR-11 | TSK-08, TSK-20, TSK-21 | TC-32, TC-44, TC-45 | Designed |
| NFR-05 | — | CMP-10 | ADR-08 | TSK-18 | TC-33 | Designed |
| IR-01 | TR-02 | CMP-01 | ADR-01 | TSK-04 | TC-34 | Designed |
| IR-02 | TR-11, TR-12 | CMP-03 | ADR-10 | TSK-04, TSK-16 | TC-35, TC-43 | Designed |
| IR-03 | — | CMP-03 | ADR-10 | TSK-04, TSK-16 | TC-42 | Designed |
| DR-01, DR-03, DR-04, DR-08 | TR-01, TR-02 | CMP-01, CMP-03, CMP-08 | ADR-02 | TSK-05, TSK-06 | TC-11, TC-12, TC-34, TC-35 | Designed |
| DR-02, DR-07, DR-09, DR-10 | TR-08 | CMP-07, CMP-08 | ADR-03, ADR-06 | TSK-01, TSK-17, TSK-21 | TC-22, TC-40 | Designed |
| DR-05, DR-06 | — | CMP-06, CMP-10 | ADR-07, ADR-09 | TSK-08, TSK-18 | TC-19, TC-33 | Designed |

## 12. Implementation Roadmap [M]

| Phase | Goal | Tasks | Dependencies | Milestone and target date | Deliverable |
|---|---|---|---|---|---|
| 0. Foundations | Services start together; CI runs; made-up data ready | TSK-01 to TSK-03 | — | 19 h; end of week 4, 2027-01-31 (projection) | Compatibility test passed; first green CI run |
| 1. Thin slice | Server ready; 2007 vintage from file to report: delinquency and default | TSK-04 to TSK-12, TSK-20 | DEP-01 to DEP-03; Phase 0 | 69 h; end of week 15, 2027-04-18 (projection) | First traced default curve in Power BI, produced on the server |
| 2. Full build | Three vintages and all measures | TSK-13 to TSK-18 | Phase 1 | 39 h; end of week 22, 2027-06-06 (projection) | All Must measures available |
| 3. Proof and release | Hand checks, restore, evidence, recording | TSK-19, TSK-21 | Phase 2 | 11 h; end of week 23, 2027-06-13 (projection) | MVP accepted by the owner |

The projection assumes 6 hours a week from 4 January 2027, no breaks and 138 hours of estimated work. Estimates are Assumed, not measured. The MVP target date itself is set no later than one week after the data is loaded (ASM-07). If time runs short, scope is reduced first, in the order agreed in Requirements §10: FR-14, then BR-04, PC-04 and FR-08.

**Deployment readiness criteria**

- ☐ All Must requirements have passing test cases (§11).
- ☐ Performance and reliability NFRs verified (TC-21, TC-31, TC-38).
- ☐ Acceptance criteria signed off by the owner; no independent reviewer.
- ☐ Run records, data quality page and recovery steps in place and tested.
- ☐ Backups configured and a restore tested.
- ☐ Access and secrets reviewed; no personal credentials in jobs.
- ☐ Rollback plan documented.

## 13. Design and Build Completion Checklist [M]

**Before implementation starts (design approval)**

- ☑ Every component traces to at least one requirement; no requirement lacks a component.
- ☑ HLD, data architecture and LLD are complete for all Must requirements. Columns are defined for the main tables; the others are completed from the official file layout in TSK-04 and TSK-07.
- ☑ Significant decisions are recorded as ADRs with alternatives and trade-offs.
- ☑ Data model, contracts, quality checks and reconciliation controls are defined.
- ☑ Test cases exist for every acceptance criterion.
- ☑ Any requirement found infeasible has a CR raised against the Requirements document. CR-01 changed the economic data sources (Requirements v1.1).
- ☑ Version 1.0 of the design is recorded with who really reviewed it. Reviewed by the owner only, 2026-12-31.
**Before you call it finished**

- ☐ Deployment readiness criteria in §12 are met.
- ☐ Traceability matrix shows every Must requirement as Tested.
- ☐ A clean clone runs with only the commands in the README.
- ☐ Actual results are recorded in §8.4, each marked Measured, Simulated or Assumed.
