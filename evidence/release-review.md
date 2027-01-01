# Release review

For test TC-22 and control CTL-05. The repository is public ([decision log](../docs/decision-log.md), S7), so every push is a publication. Prepared on 2027-01-01 for the files of this repository. **The owner decides.**

| Question | How it was checked | Result |
|---|---|---|
| Have the terms of Freddie Mac changed? | Read again at the [source](https://capitalmarkets.freddiemac.com/crt/docs/pdfs/fre_terms_conditions_sflld.pdf) | No. It is still the version of 3 November 2025 |
| Is there a real loan line, a real loan ID or a key? | `tools/privacy_check.py` and gitleaks on all files, gitleaks on all commits, search for data files | None found |
| Is there any other part of the dataset? | Search for dollar amounts and for references to lines in all documents, also in the Word files | 12 references to real lines and one loss total were taken out (decision log, O10). Counts, rates and totals remain |
| Is anything hidden in the Word files and pictures? | Comments, tracked changes, links, embedded files, metadata | No. One Word file names its last editor |
| Are there results for real loans? | Search for exports and tables | No. All measures in this repository come from made-up data |
| Is the container image clean? | List of its files and privacy check inside the image | No data files, no `.env`, no `.git` |

Everyone can see the name of the owner in the approved documents, two local folder paths in `docs/MVP_BUILD_PROMPT.md` and `docs/data-quality-spec.md`, and the email address in every commit.

Still to decide:

- O10: does the data quality specification stay without these references? Only this version was ever pushed. The full version is on the laptop of the owner.
- Before results of real loans are published: the limits of the public filter ([decision log](../docs/decision-log.md) §5).
