# Traceability matrix

Which test proves which requirement, and what is still missing. It replaces the status column "Designed" of the [Technical Design](technical-design.md) §8.3 and §11.

| Status | Meaning |
|---|---|
| **Tested** | Every part of the acceptance criterion passed on made-up data, and the result is stored in [evidence](../evidence/README.md) |
| **Partly** | The part that a computer can check passed on made-up data. The last column says what is missing |
| **Not run** | No evidence |

"Tested" alone never means tested with real loans. The real sample was loaded on the laptop on 2027-01-01 (decision S8). The last column of the test cases says what was proven with it.

## Requirements

| Requirement | Task | Test cases | Status | What is missing |
|---|---|---|---|---|
| BR-01, FR-06 Delinquency by vintage and month | TSK-10, TSK-19 | TC-01, TC-06, TC-16 | Partly | Portfolio page (TC-06) |
| BR-02, FR-07 Default by age, vintage and group | TSK-10, TSK-14 | TC-02, TC-07, TC-17, TC-41 | Partly | Default page (TC-07), owner's decision O1 |
| BR-03, FR-05 Realized loss | TSK-14 | TC-03, TC-15 | Tested | |
| BR-04, FR-08 Economic context by state and month | TSK-16 | TC-04, TC-09, TC-18 | Partly | State page (TC-04, TC-09) |
| BR-05, FR-10 Trace of every figure | TSK-08, TSK-12, TSK-19 | TC-05, TC-10, TC-20 | Partly | Five real figures traced by the owner (TC-05), Data quality page (TC-10) |
| BR-06, FR-11, FR-12 Forbearance | TSK-09, TSK-15 | TC-23, TC-24, TC-25 | Tested | |
| FR-01 Load all files unchanged | TSK-05, TSK-06 | TC-11, TC-37 | Tested | |
| FR-02 Reject a wrong layout | TSK-05 | TC-12 | Tested | |
| FR-03 Codes for missing values | TSK-07 | TC-13 | Tested | |
| FR-04 One default for each loan | TSK-09, TSK-19 | TC-14 | Partly | 20 defaults checked by hand by the owner |
| FR-09 Checks and quarantine | TSK-07, TSK-08 | TC-19 | Tested | |
| FR-13 Mark for fewer than 100 loans | TSK-17 | TC-26 | Tested | |
| FR-14 COVID-19 policy period | TSK-09 | TC-27 | Tested | |
| FR-15 Average loss and severity | TSK-14 | TC-08, TC-28 | Partly | Loss page (TC-08) |
| FR-16 Exits | TSK-14 | TC-29 | Tested | |
| FR-17 Outcomes of defaults | TSK-15 | TC-07, TC-30 | Partly | Default page (TC-07) |
| FR-18 Public version | TSK-17 | TC-36 | Tested | Owner's decision on the limits in the [decision log](decision-log.md) §5 before anything is published |
| NFR-01 Run time | TSK-13, TSK-20 | TC-31, TC-38 | Partly | Measured on the laptop. The limit for the server is not set (TC-38, paused) |
| NFR-02 A second run changes nothing | TSK-06 | TC-21, TC-37 | Tested | |
| NFR-03 Nothing private is public | TSK-02, TSK-03, TSK-20 | TC-22, TC-39 | Partly | Release review (TC-22), deployment (TC-39, paused) |
| NFR-04 Records of every run | TSK-08, TSK-20 | TC-32, TC-44, TC-45 | Partly | Server (TC-44, TC-45, paused) |
| NFR-05 Every view explains itself | TSK-18 | TC-33 | Not run | The export has the texts. The pages are not built |
| IR-01 Loan files | TSK-04 | TC-34 | Tested | |
| IR-02 BLS API | TSK-16 | TC-35, TC-43 | Tested | |
| IR-03 FRED file | TSK-16 | TC-42 | Tested | |
| DR-01, DR-03, DR-04, DR-08 Sources, layout, volume, lineage | TSK-05, TSK-06 | TC-11, TC-12, TC-34, TC-35 | Tested | |
| DR-02, DR-07, DR-09, DR-10 Ownership, retention, access, privacy | TSK-01, TSK-17, TSK-21 | TC-22, TC-40 | Partly | Backup and restore of the real raw files, release review |
| DR-05, DR-06 Cut-off date, checks on every load | TSK-08, TSK-18 | TC-19, TC-33 | Partly | Pages of the report (TC-33) |

## Test cases

The automated tests carry these numbers (`@pytest.mark.tc`), and every test run ends with a list of them. "Check" is the number of the check in `python -m crp verify`.

| TC | Proven by | Result on made-up data | Real data or owner |
|---|---|---|---|
| TC-01 | Check 5: `tools/recalculate.py`, without Spark and without code of the pipeline, returns the stored rates | Passed | Passed: 24 of 24 measures match, for one month of each vintage |
| TC-02 | `test_gold.py`, `test_gold_rules.py`, check 5 | Passed, with default O1 | |
| TC-03 | `test_gold.py`, `test_checks.py`, check 5 | Passed | |
| TC-04 | Page of the report | | Not run |
| TC-05 | Check 6 and `test_run.py` follow every measure to its files | Passed | Not run |
| TC-06 to TC-10 | Pages of the report. The numbers for the comparison are in the export | | Not run |
| TC-11 | `test_ingestion.py`, `test_containers.py`, check 3 | Passed | Passed: 50,000 loans for each vintage, every line stored |
| TC-12 | `test_ingestion.py`, `test_containers.py`, check 2 | Passed | |
| TC-13 | `test_silver.py`, `test_silver_rules.py`, check 2 | Passed | |
| TC-14 | `test_gold.py`, check 5 | Passed | 20 loans by hand: not run |
| TC-15 | `test_gold.py`, `test_checks.py`, check 3 | Passed | |
| TC-16 | `test_gold.py`, `test_gold_rules.py`, check 5 | Passed, 7.18% | |
| TC-17 | `test_gold.py`, `test_gold_rules.py`, `test_checks.py` | Passed | |
| TC-18 | `test_gold.py`, `test_gold_rules.py`, `test_checks.py` | Passed | |
| TC-19 | `test_silver.py`, check 2 | Passed | |
| TC-20 | `test_gold.py`, `test_run.py`, `test_export.py`, check 6 | Passed | |
| TC-21 | `test_run.py`, check 4 | Passed, 0 rows and $0.00 | Passed: 0 of 85 totals (rows and loss) differ |
| TC-22 | Check 9, `tools/privacy_check.py`, gitleaks | Passed for code, documents, image and outputs | Release review: the owner confirms decision O10. The first public export of real data is still to be reviewed |
| TC-23 to TC-25 | `test_gold.py`, `test_gold_rules.py`, `test_checks.py` | Passed | |
| TC-26 | `test_gold.py`, `test_public_tables.py` | Passed | |
| TC-27 | `test_gold.py` | Passed | |
| TC-28 | `test_gold.py`, `test_gold_rules.py` | Passed, $20,000 and 13.33% | |
| TC-29, TC-30 | `test_gold.py`, `test_gold_rules.py`, `test_checks.py` | Passed | |
| TC-31 | Time of a complete run | 430 s, started by Airflow | 11 min 01 s on a laptop, with 1 GB for Java |
| TC-32 | `test_run.py` | Passed | |
| TC-33 | Pages of the report | | Not run |
| TC-34 | `test_ingestion.py` | Passed | Passed: six files, 31 or 35 fields on every line |
| TC-35 | `test_economic_tables.py`, with made-up answers | Passed | Passed: one answer for all states, saved and used again |
| TC-36 | `test_public_tables.py`, `test_public_proof.py`, `test_export.py`, check 7 | Passed | Passed: the proof of the step `build-public` finds no value that can be worked out. The months start in January 2007 (D31) |
| TC-37 | `test_ingestion.py`, `test_containers.py`, check 4 | Passed | |
| TC-38, TC-39 | Server | | Not run, paused |
| TC-40 | `test_run.py`: everything is built again from the raw files | Passed | Restore on the server: not run |
| TC-41 | `test_silver.py`, `test_silver_rules.py` | Passed | |
| TC-42 | `test_economic_tables.py` | Passed | |
| TC-43 | `test_bls_fetch.py`, check 8 | Passed | |
| TC-44, TC-45 | Server | | Not run, paused |
