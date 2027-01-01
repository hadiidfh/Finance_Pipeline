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
