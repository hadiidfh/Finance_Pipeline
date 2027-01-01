---
name: verify-crp
description: Proves the Credit Risk Analytic pipeline from the outside. Drives the real command `python -m crp` on made-up data, reads the stored Delta tables and the Parquet export back, and compares them with results that were calculated in another way. Use it after every code change (suite fast) and before every pull request (suite full).
---

# Verify the credit risk pipeline

The app is the command `python -m crp`. There is no server and no screen. Its results are Delta tables, the records of every run (`ops`) and the Parquet export. All data in these runs is made up (**Simulated**). Real loan data, the real BLS API and the server are never used, except by the suite `real`, which only the owner starts.

## Launch

Nothing has to be started for the suite `fast`. It makes its own files, its own storage areas and a stand-in for the BLS API, and it needs no key.

1. Prepare Python 3.12, Java 17 and Delta Lake once, as the README describes under "Install". Spark needs Linux or WSL.
2. If they are not in the active environment, put the lines that prepare them into `~/.crp/activate` of the Linux or WSL user. The helper reads this file.
3. The suite `full` runs inside the container image. It needs Docker with about 4 GB of memory and the free ports 29092 and 8333.

## Doctor

```bash
bash .claude/skills/verify-crp/verify.sh doctor
```

Ready means: Python 3.12, Spark 4.1.4, Java 17 and one `delta-spark` file are listed. "Docker does not answer" only rules out the suite `full`. The command changes nothing.

## Drive

```bash
bash .claude/skills/verify-crp/verify.sh fast     # after every change
bash .claude/skills/verify-crp/verify.sh full     # before every pull request
```

Both call `python -m crp verify --suite <suite>`, which starts the real command as separate processes: a first run, the same files sent twice, a second run, a run with `--mode measures-only`, a changed file, a file with a wrong layout, and a complete run on a copy without planted errors. Then ten checks read what these runs left behind.

| # | Check | What must be true |
|---|---|---|
| 1 | TESTS | ruff, sqlfluff and pytest pass |
| 2 | PLANTED ERRORS | Every planted error has exactly its tags, its quarantine rules or its rejection. Every other line has none |
| 3 | BALANCE | Lines = messages = Bronze rows. Bronze = Silver + quarantine. The loss per exit code is the same in the files, Silver and `fact_loss`. Difference 0 rows and $0.00 |
| 4 | IDEMPOTENCY | A second run and a file that is sent twice change no row, no measure and no loss |
| 5 | BUSINESS RULES | The worked examples return the documented values. All seven tables of measures equal a second calculation in plain Python |
| 6 | TRACE | Every measure leads to its source files, their checksum and the run that loaded them |
| 7 | PUBLIC FILTER | Groups below 10 loans are hidden, larger ones are shown unless they give a hidden value away. No hidden value can be worked out. The months start when 10 loans are active. The private version is unchanged |
| 8 | SAVED API RESPONSE | One call to the stand-in, then the saved answer |
| 9 | PRIVACY | No key, no real loan ID and no source line in outputs, `ops` tables and files of the repository |
| 10 | CONTROL TOTALS | Only `--suite real --env prod`, with the real data and only when the owner asks. The commands are in `docs/runbook.md`, section 6 |

Statuses: `PASS`, `FAIL`, `NOT BUILT`, `NOT RUN`. The exit code is 1 if one check failed. A check that could compare nothing has failed, it never passes.

To look at one feature by hand, use the [feature map](features/README.md).

## Evidence

- The output is also in `.local/verify/fast.txt` or `full.txt`, which Git ignores. It has no loan data, because every line is masked.
- For a pull request, copy the output to `evidence/` and add a line to `evidence/README.md` with date, commit, suite and result.
- Proof means the action and the stored result: the command with its exit code, and the rows read back from the tables. A test that calls an internal function is no proof of a run.
- The only stand-in is the one for the BLS API. Kafka and the storage are real in the suite `full`.

## Cleanup

Both suites remove their own storage areas, topics and temporary folders at the end, also after a failure. `full` also removes its containers and volumes (Docker project `crp-verify`). Your own area in `~/.crp` and your own containers stay. The files in `.local/verify/` stay too.

After a hard stop, remove what is left: `docker compose --project-name crp-verify down --volumes`, and folders with the name `/tmp/crp-verify-*`.

## Helpers

- `.claude/skills/verify-crp/verify.sh doctor|fast|full`: see above. From Windows, it starts itself again in WSL. A project on a Windows drive is first copied to `~/.cache/crp-verify`, because Python and Spark are slow there.
- `CRP_VERIFY_PARALLEL=1` runs the tests beside the other runs, with two Spark sessions that took up to 6 GB together (measured with made-up data). The helper sets it for the suite `fast` when 6 GB of memory are free. `CRP_VERIFY_PARALLEL=0` switches it off.

## Report

Say first what failed or was not run. Give numbers only from the output and mark them as Simulated. Never change a rule, a limit or an expected value to make a check pass. If the same check fails three times, stop and report it.
