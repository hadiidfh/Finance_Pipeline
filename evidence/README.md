# Evidence

Results of tests, as the commands printed them. Nothing here comes from a single loan: counts, names of checks and "match" or "no match" only. Loan identifiers in these files are made up.

**Simulated** means made-up data. **Measured** means real data. Which requirement each result proves is in the [traceability matrix](../docs/traceability.md).

All results are from 2027-01-01. The column "Commit" names the version of the code that was tested.

| File | Command | Result | Data | Commit |
|---|---|---|---|---|
| [verify-fast.txt](verify-fast.txt) | `python -m crp verify --suite fast` (Linux, local files) | 9 PASS, 0 FAIL. Tests: 631 passed, 1 skipped. 1,147 s | Simulated | `1120fd2` |
| [verify-full.txt](verify-full.txt) | `python -m crp verify --suite full` (containers, with Kafka and S3 storage) | 9 PASS, 0 FAIL. Tests: 635 passed, 1 skipped. 1,930 s | Simulated | `1120fd2` |
| [clean-install.txt](clean-install.txt) | Commands of the README in an empty Ubuntu 24.04, with a clone of the local repository | Installed, complete run succeeded | Simulated | `8ac2dae` |
| [readme-kafka.txt](readme-kafka.txt) | Commands of the README with Kafka and S3 storage | Run succeeded, 14 of 14 steps | Simulated | `8ac2dae` |
| [single-steps.txt](single-steps.txt) | Every step of the DAG as a command of its own, with Kafka and S3 storage, then one complete run | 14 of 14 steps succeeded. 0 of 86 totals (rows and loss) differ from run manual__2027-01-01T00:00:00+00:00 with the same files | Simulated | `8ac2dae` |
| [feature-pages.txt](feature-pages.txt) | Statements of the [feature pages](../.claude/skills/verify-crp/features/README.md), with the real command | 25 of 25 true | Simulated | `8ac2dae` |
| [airflow-dag.txt](airflow-dag.txt) | `pytest --noconftest tests/dag`, with Airflow 3.4.1 and a stand-in for the steps | 5 passed | Simulated | `8ac2dae` |
| [airflow-run.txt](airflow-run.txt) | `airflow dags trigger credit_risk_pipeline`, with Airflow 3.4.1, Kafka and S3 storage on a laptop | Run succeeded, 14 of 14 steps, 430 s | Simulated | `8ac2dae` |
| [control-totals.txt](control-totals.txt) | `tools/control_totals.py --check pilot-2007Q1`: the second calculation in plain Python, on one real quarter. The pipeline has not read these files | 10 of 10 match | Measured | `8ac2dae` |
| [real-sample.txt](real-sample.txt) | The [commands for the real sample](../docs/runbook.md#6-the-real-sample-on-a-laptop) | Run succeeded, 14 of 14 steps. 139 of 139 control totals and 24 of 24 recalculated measures match. 0 of 85 totals (rows and loss) differ from the run before | Measured | `658fb48` |

The [release review](release-review.md) is for the owner, because the repository is public.
