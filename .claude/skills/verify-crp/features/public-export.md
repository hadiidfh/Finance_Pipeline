# The public export

A second version of the measures that may be shown to outsiders. Values from fewer than 10 loans are hidden, and so is everything that would give them away.

## Sub-features

- `start` leaves out the first months, until 10 loans are active (decision log, D31).
- `hide` empties value, numerator, denominator and loans of a small group.
- `protect` hides more values until no hidden one can be worked out, also across tables.
- `prove` stops both exports if one value could still be worked out.
- `no-loans` keeps every loan-level column out of the folder.

## How to get to it (user POV)

- The folder `export/public` after a run.
- `python -m crp build-public` and `python -m crp export` with the `--run-id` of the measures.

## Driving it with python -m crp

Preconditions: [a complete run](complete-run.md).

- **Hidden and shown.** Read `pub_loss_segment.parquet` and `agg_loss_segment.parquet`. Every rate, average, severity and total from 1 to 9 loans has `is_hidden` = true and no number. Every row with 10 or more loans equals the private row, or was hidden to protect another one.
- **Start.** `agg_delinquency_month` and `agg_state_month` have February 2007, in which 4 made-up loans are active. `pub_delinquency_month` and `pub_state_month` start in March 2007 and have every later month.
- **Counts stay.** Rows with `measure_type` = `count` are never hidden (FR-18).
- **Columns.** No file in `export/public` has a column `loan_id`, `loan_key`, `record_key` or `raw_line`.
- **Proof.** Check 7 of the suite `fast` does this for all seven tables, and solves the sums without the code of the pipeline.

## Gotchas

- With 570 made-up loans many values are hidden. That is right.
- The limits of the filter are in `docs/decision-log.md` §5. "Hidden" does not mean that an outsider with other sources can learn nothing.
