# Hand checks of the owner (TSK-19)

Two checks need a person who reads the source files: 20 defaults (AC-14) and five published figures (AC-05). **Status: not done.** They need the real sample files.

- Keep the filled forms in your private folder. They hold loan identifiers, so they must never be in this repository, in an issue or in a chat with an AI assistant. The same holds for the output of the `grep` command below.
- Only the result goes into `evidence/`, for example "TC-14: 20 of 20 agree, 2027-01-20".
- If a line does not agree, change nothing at first. Write down what the file says, and read the rule again.

## 1. Twenty defaults (AC-14)

**The rule (BRL-01).** A loan defaults in the first month in which it is 90 or more days late (status 03 or higher; XX and RA are not numbers), or in which it ends with code 02, 03 or 09. Whatever comes first counts. A forbearance plan changes nothing (BRL-09).

1. Let the tool choose 20 defaults. It takes the vintages in turn, and the same data always gives the same choice. It prints no loan.

   ```bash
   python tools/choose_defaults.py --env prod --out ~/private/hand-check.csv
   ```

   To practise with made-up data, use `--env dev --source files`.

2. For each line of the form, look at the loan in the raw file. Month, status, exit code, exit date, loss and plan are the fields 2, 4, 9, 10, 22 and 30:

   ```bash
   grep "^<loan ID>|" sample_perf_2007.txt | cut -d"|" -f2,4,9,10,22,30 | sort
   ```

3. Find the default month and the outcome yourself, **before** you look at the columns of the pipeline. Write them into `default_month_by_hand` and `outcome_by_hand`, then write yes or no into `same`.

| Outcome (BRL-16) | What the file shows |
|---|---|
| ended with a qualifying loss | Exit code 02, 03 or 09, and a value in field 22 |
| ended, loss not available | Exit code 02, 03 or 09, field 22 is empty |
| sold (code 15) | Exit code 15 |
| ended with another code | Any other exit code |
| recovered and still active | No exit code, and the last status is 00 |
| unresolved: still delinquent, RA or XX | No exit code, and the last status is 01 or higher, RA or XX |

Result: ___ of 20 agree. Date: ___

## 2. Five figures (AC-05)

Choose five figures from different pages of the report: one each for delinquency, default, loss, forbearance and a state.

| No. | Page, vintage, group, month | Value in the report | Run on the page | Files and checksums found | Value after the second calculation | Same |
|---|---|---|---|---|---|---|
| 1 | Portfolio | | | | | |
| 2 | Default | | | | | |
| 3 | Loss | | | | | |
| 4 | Forbearance | | | | | |
| 5 | State and economy | | | | | |

For each figure:

1. Read the run at the bottom of the page. The file `run_input.parquet` of the private export lists the source files of this run with their checksums, and `run_log.parquet` its steps.
2. Compare the checksums with your files: `sha256sum sample_perf_2007.txt`.
3. Calculate the figure again. For delinquency, use the independent tool, which reads the raw file and shares no code with the pipeline: `python tools/recalculate.py --perf sample_perf_2007.txt --vintage 2007 --month 201206 --export <private export folder>`. For the other figures, start a second run. `KPI-02` must then say that 0 rows and $0.00 differ, and the figure must be the same.

Result: ___ of 5 agree. Date: ___
