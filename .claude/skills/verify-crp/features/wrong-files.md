# Reject wrong files

A file that cannot be right stops the run before anything is sent. The source folder is only read.

## Sub-features

- `layout` finds a line without 31 or 35 fields and names the line number.
- `missing` names every file that is not there.
- `changed` finds other content under a name that was loaded before.
- `never-replace` keeps `add-raw` from overwriting a file.

## How to get to it (user POV)

- `python -m crp check-files`, or `run`, which starts with it.
- `python -m crp add-raw --from <folder>`.

## Driving it with python -m crp

Preconditions: the baseline of the [index](README.md). Copy the made-up files first and change only the copy.

- **Wrong layout.** Replace `sample_perf_2007.txt` in the copy by `bad/sample_perf_2007.txt`, use a new `CRP_AREA`, then `add-raw` and `run`. Exit code 3. The message names the file, line 499 and "35 fields". `load-bronze` did not run.
- **Missing file.** Remove `sample_perf_2015.txt` from the copy, use a new `CRP_AREA` and run `add-raw`. Exit code 2, the message names the file, and nothing was copied.
- **Changed file.** After a complete run, replace the raw file `sample_orig_2007.txt` in the storage area by `changed/sample_orig_2007.txt` and run. Exit code 3, "other content".
- **Never replace.** Run `add-raw` with the changed file in the source folder. Exit code 1, "differs from the file in the raw area".
- **Proof.** Exit code and message, and the number of messages in `work/messages` before and after.

## Gotchas

- A line with the right number of fields and a wrong value is not a wrong file. It goes to Silver with a tag, or to the quarantine.
