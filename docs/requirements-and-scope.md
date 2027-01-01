# Business Requirements & Scope

> Markdown copy of [requirements-and-scope.docx](requirements-and-scope.docx), so that it can be read and searched in Git. The Word file is the original.

Portfolio project · Data engineer, finance and banking

**Purpose:** State the problem in one page, then turn it into requirements that the business can agree to and an engineer can build and test. It combines the Business Requirements Document (BRD), Product Requirements Document (PRD) and Software Requirements Specification (SRS) in one place. It says WHAT the solution must achieve, never HOW it is built.

| Starts from | Produces (handoff to Technical Design) |
|---|---|
| A known problem or request, access to the people or sources that understand it, and a first look at the data. | Problem brief (PRB, OBJ, SOL). Prioritized requirements: BR, BRL, PC, FR, NFR, IR, DR, each with acceptance criteria (AC). Controls (CTL), KPIs, three-layer scope and a traceability matrix. |

**The three requirement layers.** Keep them apart: each layer answers a different question and is approved by a different person.

| Layer | Answers | Written from the view of | Example | Approved by |
|---|---|---|---|---|
| Business (BRD) | What outcome must the business achieve? | The business; no system mentioned | Finance must know the reconciliation status of every bank transaction by 08:00 each working day. | Business owner |
| Product (PRD) | What will the product let its users do? | The user; capabilities and journeys | Analysts work through unmatched transactions in an exception queue. | Product owner / business owner |
| Software (SRS) | What must the system do, measurably? | The system; testable "shall" statements | The system shall load each daily bank file and reconcile row counts to the file's control total. | Business owner + lead engineer |

**Table of contents**

1. Document Information [M]
1. Problem Brief [M · Framing]
1. Stakeholder Analysis [M · Domain]
1. Business Objectives & Success Metrics [M · Domain]
1. Business Requirements [M · Domain]
1. Product Requirements [M · Domain]
1. Software Requirements [M · Design]
1. Data-Specific Requirements [M · Domain]
1. Scope Definition [M · Framing]
1. Requirements Prioritization [M]
1. Requirements Traceability Matrix [M · Framing]
1. Requirements Completion Checklist [M]
1. References

## 1. Document Information [M]

| Field | Entry |
|---|---|
| Project name / ID | Credit Risk Analytic |
| Document owner | Fajri Hadiid Abdani, Data Engineer |
| Project basis | Personal, public data |
| My role | Sole project owner and data engineer; all project decisions. |
| Contributors | No other person. An AI assistant (Claude) drafted this version from the owner's research and decisions. |
| Version / Status | 1.1 / Approved (requirements baseline) |
| Date | 2026-12-31 |
| Approver(s) | Fajri Hadiid Abdani (the only real approver), approved 2026-12-31. No independent reviewer. Personas in §3 cannot approve. |

**Change log**

| Version | Date | Author | Change summary | CR ID |
|---|---|---|---|---|
| 0.1 | 2026-12-31 | Fajri Hadiid Abdani | Initial draft, MVP scope | — |
| 0.2 | 2026-12-31 | Fajri Hadiid Abdani | Owner decisions recorded: six FICO × LTV groups, comparison at month 60, forbearance reporting, 100-loan rule, manual test sizes | — |
| 0.3 | 2026-12-31 | Fajri Hadiid Abdani | Default during forbearance and COVID-19 policy period defined; yearly forbearance reporting; references added (§13) | — |
| 0.4 | 2026-12-31 | Fajri Hadiid Abdani | Yearly figures assign each loss to its default year (BRL-13) | — |
| 0.5 | 2026-12-31 | Fajri Hadiid Abdani | Owner decisions recorded: denominators (BRL-14, BRL-15), qualifying loss and code 15 (BRL-03), default outcomes (BRL-16), loss after forbearance (BRL-17), low-observations mark for every rate (BRL-10); FR-15 to FR-17 added | — |
| 0.6 | 2026-12-31 | Fajri Hadiid Abdani | Owner decisions recorded: RA left out of the monthly denominator (BRL-14); unresolved defaults shown in three parts (BRL-16); OBJ-02 narrowed; critical checks defined (KPI-01); FR-14 moved to Should | — |
| 0.7 | 2026-12-31 | Fajri Hadiid Abdani | Acceptance criteria added for NFR-01, NFR-04, NFR-05, IR-01 and IR-02 (AC-31 to AC-35) | — |
| 0.8 | 2026-12-31 | Fajri Hadiid Abdani | REF-04 read and kept as a source for BRL-12; RSK-06 now states that older COVID-19 plans could continue after October 2023 | — |
| 0.9 | 2026-12-31 | Fajri Hadiid Abdani | PRB-01 now explains why the cost cannot be measured and what the problem causes | — |
| 0.10 | 2026-12-31 | Fajri Hadiid Abdani | Owner decisions recorded: BR-02 covers FICO × LTV groups; raw files kept for 12 months (DR-07); roles in §1 confirmed; small results hidden in the public version (BRL-18, FR-18) | — |
| 0.11 | 2026-12-31 | Fajri Hadiid Abdani | REF-06 read: BRL-07, CTL-05, NFR-03, DR-10 and CON-01 aligned with the terms; CON-02 and RSK-09 added | — |
| 0.12 | 2026-12-31 | Fajri Hadiid Abdani | Download dates and the rule for the MVP date recorded (DEP-01, DEP-02, ASM-07); priorities proposed for NFR and IR; ASM-05 covers the status threshold; template guide text removed | — |
| 1.0 | 2026-12-31 | Fajri Hadiid Abdani | Requirements baseline approved by the owner; NFR and IR priorities agreed. Open until data is loaded: ASM-05, ASM-06, ASM-07 (date), ASM-09 and the counts in §8.1 | — |
| 1.1 | 2026-12-31 | Fajri Hadiid Abdani | Source change decided by the owner after checking terms of use: state unemployment comes from the BLS API; the mortgage rate stays with FRED as a file downloaded by hand. IR-02 changed; IR-03, DEP-03, AC-37, CON-03, RSK-10 to RSK-12, REF-08 and REF-09 added | CR-01 |

## 2. Problem Brief [M · Framing]

### 2.1 Background

Freddie Mac buys or guarantees US home mortgages and publishes de-identified data on them: one record when a loan starts, then one record each month until it ends. This project takes the view of a credit risk team (persona) that must monitor those loans. The MVP uses the sample files for three vintages, 2007, 2015 and 2020, with 50,000 loans each.

### 2.2 Problem statement

| PRB ID | Problem statement | Evidence | Basis (Measured / Simulated / Assumed) |
|---|---|---|---|
| PRB-01 | A credit risk team cannot state, on one agreed definition, how many mortgages were delinquent, defaulted and lost money in each vintage. Cost: cannot be measured, because the team is a persona. Effect: without one agreed definition, two analysts can report different default rates for the same vintage. BRL-15 sets the definition used in this project. | Research report §9.3, §10.3 (business problem) | Assumed (persona) |
| PRB-02 | The raw loan files are easy to misread: no column headers, codes that look like values (FICO 9999), and loss signs that reversed in Release 47. An unnoticed error would misstate default or loss. | Research report §4.1 F, from publisher documentation | Assumed impact; data issues are documented, not yet measured |
| PRB-03 | Loan performance and economic conditions sit in separate sources with different time and geographic detail, so the team cannot view them together. | Research report §4.7, §10.5 | Assumed (persona) |

### 2.3 Reframing log

| How it was first stated | What I questioned | What I learned, and the new statement |
|---|---|---|
| "Analyse mortgage credit loss and portfolio risk." (Scope 3) | Is an analysis enough if nobody can repeat or trace the figures? | The figures must be trustworthy before they are interesting. The problem became repeatable, traceable measurement. |
| "Build the full platform, including PD, LGD, EAD and expected loss." | Which of these can be trusted before default and loss records are verified? | None: they are all calculated from those records. The MVP measures what happened; estimates come later. |
| "Compare total losses between vintages." | Have the vintages had equal time to default and lose money? | No. A 2020 loan is much younger than a 2007 loan, so vintages must be compared at the same loan age. |

### 2.4 Goal and chosen direction

| OBJ ID | Objective (specific, measurable, with a date) | Linked problem | Success measure |
|---|---|---|---|
| OBJ-01 | Make loan data for the 2007, 2015 and 2020 vintages reliable, repeatable and traceable to source by the MVP target date (ASM-07) | PRB-02 | All critical data checks pass; a repeat run gives identical results |
| OBJ-02 | Measure delinquency by vintage, and default and realized loss by vintage and by FICO × LTV group, on one documented definition by the MVP target date (ASM-07) | PRB-01 | All MVP measures available for 3 of 3 vintages |
| OBJ-03 | Show delinquency beside unemployment and mortgage rates by state and month by the MVP target date (ASM-07) | PRB-03 | Combined state-month view covers all three vintages |

| SOL ID | Chosen direction | Why this one | What I rejected, and why |
|---|---|---|---|
| SOL-01 | A repeatable batch process that checks loan and economic data, records default and loss events, and publishes aggregate risk measures | Addresses all three problems, and gives later risk estimates a verified base | Manual one-off analysis of the files (no new build): not repeatable. Full platform at once: too wide before the records are verified. Real-time processing: sources publish in batches. |

### 2.5 Finance and banking domain notes [M · Domain]

| Topic | How it works here | What it means for the data |
|---|---|---|
| Delinquency is not default | A borrower can miss payments and then catch up (cure). Status is reported monthly. | Keep every monthly record, not only the latest status |
| Default is not full loss | After default the property may be sold; proceeds, insurance and costs decide the loss. | Record default and loss as separate events |
| Loan exit codes | A loan can leave by payoff (01) or by a credit event (02 third-party sale, 03 short sale or charge-off, 09 property disposition). | Never treat every ended loan as a default |
| Loss sign | From Release 47, losses and expenses are positive; recoveries and gains are negative. | Use one release only; do not "correct" negative recoveries |
| Missing loss | Actual Loss exists only for exit codes 02, 03, 09 and 15. | Leave missing losses missing; never replace them with zero |
| Payment forbearance | Delinquency can rise sharply during forbearance and never produce a loss. COVID-19 plans could last up to 18 months for borrowers already in a plan on 28 February 2021 (REF-05). | Flag forbearance separately, and show how many of these defaults led to a loss and how much |
| Rates from few loans | Two states can show similar rates from very different numbers of loans. Illustration: 50 of 500 loans is 10%; 5 of 45 is 11.11%. | Show the number of loans beside each rate, and mark rates based on fewer than 100 loans in the denominator |

## 3. Stakeholder Analysis [M · Domain]

Stakeholders marked "(persona)" are fictional. They are based on the credit risk team named in the research report (§10.3), not on interviews. The auditor role was added to represent the need for traceable figures.

| STK ID | Stakeholder | Role in project | Responsibilities | Expectations and needs | Decision authority (Approves / Consulted / Informed) | Influence / Interest (H/M/L) |
|---|---|---|---|---|---|---|
| STK-01 | Fajri Hadiid Abdani | Project owner, data engineer | Decides scope and definitions; builds and tests | Complete, credible portfolio project | Approves | H / H |
| STK-02 | Credit risk manager (persona) | Business owner | Uses risk measures to monitor the portfolio | Comparable default and loss by vintage | Consulted | H / H |
| STK-03 | Credit risk analyst (persona) | Primary user | Explores segments and explains changes | Clear definitions; segment detail | Consulted | M / H |
| STK-04 | Internal auditor (persona) | Reviewer | Checks that figures can be proven | Trace from figure to source | Informed | M / M |
| STK-05 | Freddie Mac; Federal Reserve Bank of St. Louis; US Bureau of Labor Statistics (BLS) | Data publishers | Publish the data and set terms of use | Terms respected | Not involved | H / L |

### 3.1 Decision responsibilities [O]

| Decision | Responsible | Accountable | Consulted | Informed |
|---|---|---|---|---|
| Approve requirements baseline | STK-01 | STK-01 | — (personas only) | — |
| Set or change the default definition | STK-01 | STK-01 | — (personas only) | — |
| Accept the MVP | STK-01 | STK-01 | — (personas only) | — |

## 4. Business Objectives & Success Metrics [M · Domain]

| OBJ ID | KPI ID | KPI | Baseline | Target | Measurement method | Frequency | Data source | Owner |
|---|---|---|---|---|---|---|---|---|
| OBJ-01 | KPI-01 | Critical data checks passed | None (not built yet) | 100% | Passed ÷ all critical checks in §8.3. A check is critical when its action is Stop, Reject or Quarantine. A Quarantine check passes when every failing record is quarantined and counted. | Each run | Check results | STK-01 |
| OBJ-01 | KPI-02 | Difference on repeat run | None (not built yet) | 0 rows; $0 loss | Run twice on the same files and compare | Before release | Run records | STK-01 |
| OBJ-02 | KPI-03 | Vintages loaded and reconciled (leading) | 0 of 3 | 3 of 3 | Count of vintages passing AC-11 | Each run | Check results | STK-01 |
| OBJ-02 | KPI-04 | Vintages with all MVP measures | 0 of 3 | 3 of 3 | Count against PC-01 to PC-03 | Before release | Published measures | STK-01 |
| OBJ-03 | KPI-05 | Loan-months matched to economic data | None (not built yet) | 100% where a state series exists | Matched ÷ eligible loan-months; list the rest | Each run | Check results | STK-01 |

## 5. Business Requirements [M · Domain]

### 5.1 Business needs [O]

| Need | Raised by (STK) | Linked OBJ |
|---|---|---|
| Confidence that delinquency, default and loss figures are correct and repeatable | STK-02, STK-04 | OBJ-01 |
| A fair comparison of vintages and borrower segments | STK-02, STK-03 | OBJ-02 |
| Economic context beside loan performance | STK-02 | OBJ-03 |

### 5.2 Business requirements and acceptance criteria

| BR ID | Business requirement | Rationale | Source (STK) | Linked OBJ | Priority (MoSCoW) | Business acceptance criterion |
|---|---|---|---|---|---|---|
| BR-01 | The credit risk manager must be able to see, for each vintage and month, how many loans and how much balance are 30+ and 90+ days delinquent. | Shows whether the portfolio is getting worse | STK-02 | OBJ-02 | Must | AC-01: Both measures exist for every reported month of all 3 vintages, and an independent recalculation of one month per vintage matches exactly. |
| BR-02 | The credit risk team must be able to compare defaults fairly between vintages and between FICO × LTV groups. | Older loans have had more time to default; groups show where defaults are concentrated | STK-02 | OBJ-02 | Must | AC-02: Cumulative default is shown by loan age for each vintage and each FICO × LTV group, and the headline comparison uses loan age 60 months for all of them. |
| BR-03 | The credit risk team must know the realized loss by vintage and FICO × LTV group. | Shows where money was lost | STK-03 | OBJ-02 | Must | AC-03: Group losses add up to the vintage total, and loans without a loss value are counted separately. |
| BR-04 | The credit risk manager must be able to see delinquency beside unemployment and mortgage rates by state and month. | Gives economic context | STK-02 | OBJ-03 | Must | AC-04: A reader can view all three for any covered state and month. |
| BR-05 | The auditor must be able to trace any published figure to its source and repeat it. | Unproven figures cannot be trusted | STK-04 | OBJ-01 | Must | AC-05: Five published figures chosen by the owner are traced to source files and reproduced exactly. |
| BR-06 | The credit risk team must know how many loans defaulted during forbearance, how many of those led to an actual loss, and how large the loss was. | Forbearance can raise delinquency without causing a loss | STK-02 | OBJ-02 | Must | AC-23: For each vintage and calendar year, loans in forbearance are shown, and all defaults are split into three groups: during forbearance, outside forbearance and "not available". Each group shows its number of defaults, the number that led to a loss, and its net total loss. |

### 5.3 Business rules

| BRL ID | Rule | Authority / source | Example |
|---|---|---|---|
| BRL-01 | A loan defaults at the first month in which it is 90 or more days delinquent, or exits with code 02, 03 or 09. Each loan has at most one default event. | Project owner decision, 2026-12-31 | 90 days late in May, sold under code 09 in December: default month is May |
| BRL-02 | Delinquency status counts 30-day steps: 01 is 30–59 days, 02 is 60–89, 03 is 90–119. Status XX (not available) and RA (property acquired) are not numbers and are reported separately (BRL-14). | Publisher documentation | Status 02 counts in 30+, not in 90+ |
| BRL-03 | Realized loss covers exit codes 02, 03 and 09. A qualifying loss is an Actual Loss value on a loan that exited with one of these codes. Code 15 (whole loan sale) is reported on a separate line. A loan that met BRL-01 before a code 15 sale stays a default in its default month. | Project owner decision, 2026-12-31 | 90 days late in May, sold under code 15 in December: default in May, outcome "sold (code 15)", loss not in the main total |
| BRL-04 | Loss severity is total Actual Loss divided by total balance at removal. Average loss is total Actual Loss divided by the number of loans. Both use only loans with a qualifying loss (BRL-03). | Severity: research report §10.1. Average loss: project owner decision, 2026-12-31 | Losses of $28,000 and $12,000 on balances of $200,000 and $100,000: average $20,000, severity 13.33% (illustrative) |
| BRL-05 | Vintages are compared at loan age 60 months. | Project owner decision, 2026-12-31 | 2007 at month 60 against 2020 at month 60 |
| BRL-06 | Delinquency status rises by at most one step a month. Breaches are reported, not corrected. | Research report §6.7 | 01 to 03 in one month is flagged |
| BRL-07 | Only code, documentation and aggregate research results may be published, and only for noncommercial purposes. A published item must not contain any part of the dataset, allow any part to be derived or recreated, or identify a person. | REF-06, terms on research results and Derived Products | A loan-level table is never published |
| BRL-08 | Loans are placed in six groups by FICO and LTV at origination. LTV up to 80%: (1) FICO below 680, (2) 680–739, (3) 740 and above. LTV above 80%: (4) FICO below 680, (5) 680–739, (6) 740 and above. | Federal Reserve (REF-01); project owner decision, 2026-12-31 | FICO 700, LTV 85%: group 5 |
| BRL-09 | Forbearance alone is not a default. A loan in forbearance that meets BRL-01 is still counted as a default. Default and realized loss are recorded separately. | Project owner decision, 2026-12-31 | In forbearance, 60 days late: no default. In forbearance, 90 days late: default |
| BRL-10 | All results stay visible in the private version; BRL-18 applies to the public version. Any rate, average loss or severity based on fewer than 100 loans in its denominator is marked "low observations". For severity and balance rates, count the loans behind the balance. The mark is a first warning about reliability, not a statistical test and not a reason to remove a result. | Project owner decision, 2026-12-31 | 45 loans in the denominator: rate shown and marked. 500 loans: rate shown, no mark |
| BRL-11 | A default is "during forbearance" when the Borrower Assistance Plan is F in the same month as the default event. It is "not available" when the default month is before January 2014, and "outside forbearance" in all other cases. | Code F: REF-02; project owner decision, 2026-12-31 | Default in May 2020 with plan F in May 2020: during forbearance |
| BRL-12 | The COVID-19 policy period is March 2020 to October 2023, by reporting month. It is a historical policy reference, not proof that COVID-19 caused a forbearance. Forbearance is still recorded after October 2023. | REF-03 (p. 1 for the start, pp. 4–5 for the last entry month), REF-04; project owner decision, 2026-12-31 | Plan F in January 2024: forbearance, outside the policy period |
| BRL-13 | In yearly figures, a realized loss is assigned to the year of the default month, because the credit problem that led to the loss began then. The month in which the loss was recorded is also kept. | Project owner decision, 2026-12-31 | Default in 2020, loss recorded in 2022: reported under 2020 |
| BRL-14 | A loan is active in a month when it has a monthly record and has not ended (no exit code). The monthly delinquency rate divides by active loans whose status is current or a number of days late. Status XX and status RA are left out of the denominator, are not counted as 30+ or 90+, and are each shown as a separate number. | Project owner decision, 2026-12-31 | 200 active loans, of which 4 are XX, 1 is RA and 14 are 30+: 14 ÷ 195 = 7.18% |
| BRL-15 | The cumulative default rate divides the number of loans defaulted up to a loan age by the original number of loans in the same vintage or FICO × LTV group, not by the loans still active. | Project owner decision, 2026-12-31 | 1,500 defaults by month 60 from 50,000 original loans: 3% (illustrative) |
| BRL-16 | Each defaulted loan has one outcome at the data cut-off: ended with a qualifying loss; ended with code 02, 03 or 09 but loss not available; sold (code 15); ended with another code; recovered and still active (status current); or unresolved. Unresolved means not ended and not recovered. It is shown in three parts: still delinquent, status RA and status XX. | Project owner decision, 2026-12-31 | Default in 2021, current on 30 June 2026: recovered and still active. 60 days late on that date: unresolved, still delinquent |
| BRL-17 | A default led to a loss when its qualifying loss is above zero. Net total loss adds every qualifying loss, including zero and negative values (gains). | Project owner decision, 2026-12-31 | Two defaults with $28,000 and −$3,000: one led to a loss, net total loss $25,000 |
| BRL-18 | In the public version, a rate with fewer than 10 loans in its denominator is hidden, and so is any balance, loss, average loss or severity that comes from fewer than 10 loans. If a hidden value could be worked out from a total, another value is hidden or combined as well. The private version keeps every result. | Project owner decision, 2026-12-31; supports BRL-07 | A state with one loss of $28,000: hidden in public, shown in private |

### 5.4 Business process expectations [O]

| Process step | Actor | Today | Expected future state | Change impact (H/M/L) |
|---|---|---|---|---|
| Prepare loan data | Data engineer | No process exists yet | Repeatable, checked and recorded | H |
| Measure risk | Analyst | No process exists yet | Reads published measures with one definition | H |

The business scope boundary is recorded once, in §9.

### 5.5 Controls and regulatory needs [M · Domain]

| CTL ID | Risk | Control | Authority / source | Linked requirement |
|---|---|---|---|---|
| CTL-01 | A file loads only partly and nobody notices | Rows loaded must equal lines in the file | Good data practice | FR-01 |
| CTL-02 | A record disappears between steps | Accepted plus quarantined records must equal records received | Good data practice | FR-09 |
| CTL-03 | A loss is counted many times when joined to monthly records | Total loss after processing must equal the source total for the same loans | Good data practice | FR-05 |
| CTL-04 | A changed file layout shifts values into wrong fields | Files with an unexpected layout are rejected | Good data practice | FR-02 |
| CTL-05 | Loan-level data is published by mistake | Before release, review every public item against BRL-07 and BRL-18, and check whether the terms have changed | REF-06, terms on research results and on redistribution | NFR-03, FR-18 |

## 6. Product Requirements [M · Domain]

### 6.1 Product vision

For credit risk teams who need default and loss figures they can trust, the Credit Risk Analytic MVP is a set of checked risk measures that shows delinquency by vintage, and default and realized loss by vintage and FICO × LTV group. Unlike a one-off analysis, it gives the same result when repeated and shows where each figure came from.

### 6.2 User roles

| Role | Description | Goals | Permissions | Approx. users |
|---|---|---|---|---|
| Credit risk manager (persona) | Monitors the portfolio | Compare vintages | View measures | N/A (persona) |
| Credit risk analyst (persona) | Explores segments | Find higher-risk groups | View measures and definitions | N/A (persona) |
| Internal auditor (persona) | Reviews evidence | Trace figures | View check results and run records | N/A (persona) |
| Data operator | Runs the process | Complete, correct runs | Run and rerun; no edits to source data | 1 (STK-01) |

### 6.3 Product capabilities

| PC ID | Capability | Description | User roles | Linked BR | Priority |
|---|---|---|---|---|---|
| PC-01 | Portfolio monitoring | Active loans, active balance, 30+ and 90+ delinquency by vintage and month, with the number of loans in status XX and RA | Manager, analyst | BR-01 | Must |
| PC-02 | Default and credit events | Cumulative default by loan age for each vintage and FICO × LTV group; how loans exited; outcome of each default, including unresolved; defaults during and outside forbearance, how many led to a loss and the amount | Manager, analyst | BR-02, BR-06 | Must |
| PC-03 | Realized loss | Total loss, average loss and severity by vintage and FICO × LTV group; code 15 losses on a separate line | Manager, analyst | BR-03 | Must |
| PC-04 | Economic context | Delinquency, number of active loans, unemployment and mortgage rate by state and month, with the low-observations mark | Manager, analyst | BR-04 | Must |
| PC-05 | Data quality and trace view | Check results, quarantined counts, release and run behind each figure | Auditor, operator | BR-05 | Should |

### 6.4 User journeys

**Journey J-01: Compare vintages — Role: Credit risk analyst (persona) · Trigger: a question about which vintage performed worst**

1. Opens the default view and reads the definition of default.
1. Compares the three vintages at loan age 60 months.
1. Opens the loss view and splits the result by FICO × LTV group.
1. Checks the number of loans behind each result before drawing a conclusion.
Outcome: a fair comparison, with any small group clearly marked.

**Journey J-02: Trace a figure — Role: Internal auditor (persona) · Trigger: a published loss total is questioned**

1. Selects the published figure and finds its run identifier.
1. Opens the run record and reads the release and source files.
1. Reviews the check results and quarantined counts for that run.
1. Has the run repeated on the same files and compares the totals.
Outcome: the figure is reproduced exactly, or the difference is explained.

### 6.5 Expected product behavior

| Situation | Expected behavior |
|---|---|
| A file is missing or has an unexpected layout | The run stops for that file; no partial result is shown as complete |
| FICO or LTV is not available for a loan | The loan appears in an "Unknown" group and stays in the totals |
| A loan ended with a credit event but has no loss value | It is counted as "loss not available", never as zero |
| A defaulted loan is later sold under exit code 15 | It stays a default in its default month, with outcome "sold (code 15)"; its loss is shown on a separate line (BRL-03) |
| A loan has status XX or RA in a month | It is counted separately and never shown as current or as 30+ or 90+ (BRL-14) |
| A state has no matching unemployment series | Delinquency is still shown; unemployment is marked "not available" |
| A rate, average or severity is based on very few loans | With fewer than 100 loans in the denominator, the result stays visible in the private version and is marked "low observations" (BRL-10) |
| A result in the public version comes from fewer than 10 loans | It is shown as "hidden: too few loans" (BRL-18) |
| Forbearance information is not available (before January 2014) | Forbearance is shown as "not available", never as "no forbearance" |
| A loan is in forbearance after October 2023 | It is still shown as forbearance, outside the COVID-19 policy period (BRL-12) |

### 6.6 Product acceptance criteria

| AC ID | Linked PC | Given | When | Then |
|---|---|---|---|---|
| AC-06 | PC-01 | All three vintages are processed | A user selects a vintage and month | Active loans, active balance, both delinquency rates and the number of loans in status XX and RA appear |
| AC-07 | PC-02 | Default events exist | A user compares vintages or FICO × LTV groups | Rates at loan age 60 months appear with the original number of loans, the default definition and the number of unresolved defaults |
| AC-08 | PC-03 | Loss records exist | A user selects a FICO × LTV group | Loss, average loss, severity, number of loans and number without a loss value appear, with the mark if fewer than 100 loans are in the denominator |
| AC-09 | PC-04 | Economic data is matched | A user selects a state and month | Delinquency, active loans, unemployment and mortgage rate appear together, with the mark if fewer than 100 loans are in the rate's denominator |
| AC-10 | PC-05 | A run has finished | An auditor opens a figure's run record | Release, source files, run time and check results appear |

## 7. Software Requirements [M · Design]

### 7.1 Functional requirements

| FR ID | Requirement | Linked PC | Priority | Acceptance criterion |
|---|---|---|---|---|
| FR-01 | The system shall load the origination and performance sample files for 2007, 2015 and 2020 from Release 48, unchanged, with source file, release, vintage and load time. | PC-01, PC-05 | Must | AC-11: Rows loaded equal lines in each file, and each vintage has 50,000 distinct loans. |
| FR-02 | The system shall reject a file whose number of columns differs from the published layout. | PC-05 | Must | AC-12: A test file with one column removed is rejected. |
| FR-03 | The system shall treat documented placeholder codes as missing and keep a flag with the reason. | PC-01, PC-03 | Must | AC-13: No placeholder remains as a value; flag counts equal code counts in the source. |
| FR-04 | The system shall create at most one default event per loan using BRL-01. | PC-02 | Must | AC-14: No loan has two events; 20 loans checked by hand all agree. |
| FR-05 | The system shall create one loss record per loan with a qualifying loss (BRL-03), and shall keep code 15 losses separate from the main total. | PC-03 | Must | AC-15: The main total equals the source total for exit codes 02, 03 and 09, and the code 15 total equals the source total for code 15. |
| FR-06 | The system shall calculate monthly active loans, active balance, and 30+ and 90+ delinquency by vintage using BRL-14, and shall show the number of loans in status XX and RA separately. | PC-01 | Must | AC-16: 90+ never exceeds 30+, and 30+ never exceeds the denominator. Loans in the denominator plus XX plus RA equal active loans. The BRL-14 example returns 7.18%. |
| FR-07 | The system shall calculate cumulative default by vintage, by the six groups in BRL-08 and by loan age using BRL-15, and total loss by vintage and the same six groups. | PC-02, PC-03 | Must | AC-17: Groups, including "Unknown", add up to the vintage total, and the cumulative default denominator is the same at every loan age. |
| FR-08 | The system shall match seasonally adjusted state unemployment and the monthly average of the weekly mortgage rate to loans by state and month. | PC-04 | Must | AC-18: Matching does not change the number of loan-months; unmatched states are listed. |
| FR-09 | The system shall run the checks in §8.3, quarantine failing records and store results for each run. | PC-05 | Must | AC-19: A duplicate added to a test file is quarantined and recorded. |
| FR-10 | The system shall link every published measure to its run, release and source files. | PC-05 | Must | AC-20: Every published measure carries a run identifier that resolves to its source files. |
| FR-11 | The system shall identify forbearance from the Borrower Assistance Plan attribute (value F) for every month where it is available, including after October 2023, and keep it separate from delinquency and default. | PC-02 | Must | AC-24: The number of forbearance records equals the source, and periods before January 2014 show "not available". |
| FR-12 | The system shall report by vintage and calendar year the loans in forbearance and all defaults, and shall split defaults into during forbearance, outside forbearance and "not available" (BRL-11). For each group it shall show the number of defaults, the number that led to a loss, and net total loss (BRL-17). Losses follow BRL-13. | PC-02 | Must | AC-25: The three groups add up to all defaults, all defaults that led to a loss, and the main loss total. A test loan with default in 2020 and loss in 2022 appears under 2020. |
| FR-13 | The system shall mark every rate, average loss and severity with fewer than 100 loans in its denominator (BRL-10) and keep it in the private version. | PC-01 to PC-04 | Must | AC-26: Tests with 99 and 100 loans in the denominator show a mark for 99 only, for state-month and FICO × LTV results; no result is removed from the private version. |
| FR-14 | The system shall identify the COVID-19 policy period from the reporting month, and separately identify forbearance within that period (BRL-12). | PC-02 | Should | AC-27: February 2020 and November 2023 fall outside the period; March 2020 and October 2023 fall inside. |
| FR-15 | The system shall calculate average loss and loss severity by vintage and the six groups in BRL-08, using BRL-04. | PC-03 | Must | AC-28: The BRL-04 example returns $20,000 and 13.33%. Adding a test loan without a loss value changes neither result. |
| FR-16 | The system shall count ended loans by vintage and exit code, and loans that have not ended. | PC-02 | Must | AC-29: Counts for all exit codes plus loans not ended equal all loans in the vintage. |
| FR-17 | The system shall assign one outcome to each defaulted loan using BRL-16 and report the number of defaults by outcome, vintage and default year, with unresolved defaults split into still delinquent, RA and XX. | PC-02 | Must | AC-30: Outcomes add up to all defaults, and the three parts add up to unresolved defaults. A test loan 90 days late in May and sold under code 15 in December is a May default with outcome "sold (code 15)". |
| FR-18 | The system shall produce a public version of the results that hides small values using BRL-18. | PC-01 to PC-04 | Must | AC-36: Tests with 9 and 10 loans hide the result for 9 only. No hidden value can be calculated from the values shown. The private version is unchanged. |

### 7.2 Non-functional requirements

| NFR ID | Category | Requirement | Linked BR / PC | Verification |
|---|---|---|---|---|
| NFR-01 | Performance and scalability | A full run of all three vintages shall finish within [limit to be set after the first full run: ASM-06]. | BR-05 | AC-31: One timed full run of all three vintages finishes within the limit set in ASM-06 |
| NFR-02 | Reliability and availability | Running the same files again shall create no duplicates and give identical results. | BR-05 | AC-21: two runs show the same row counts and total loss |
| NFR-03 | Security and access | No raw or loan-level data and no access keys shall be in any public location. Test files in a public location shall contain made-up data only. | BR-05 | AC-22: review of all public files before release |
| NFR-04 | Auditability | Run records and check results shall be kept for every run used in a published result. | BR-05 | AC-32: Every run behind a published figure has a run record and stored check results |
| NFR-05 | Usability | Every view shall show the release, data cut-off and definitions used. | PC-01 to PC-04 | AC-33: Every view shows the release, the data cut-off and the definitions used |

### 7.3 Integration requirements

| IR ID | External system | Direction (In / Out) | Data exchanged | Frequency | Format / protocol | System owner | Linked FR |
|---|---|---|---|---|---|---|---|
| IR-01 | Freddie Mac loan data download | In | Origination and performance sample files | Once for the MVP | Pipe-delimited text, no header | Freddie Mac | FR-01 |
| IR-02 | BLS Public Data API | In | State unemployment, seasonally adjusted | Once for the MVP | JSON | US Bureau of Labor Statistics | FR-08 |
| IR-03 | FRED (St. Louis Fed) | In | National 30-year mortgage rate | Once for the MVP | CSV, downloaded by hand | Federal Reserve Bank of St. Louis | FR-08 |

AC-34 (IR-01): The origination and performance sample files for 2007, 2015 and 2020 are received from Release 48 and can be read.

AC-35 (IR-02): State unemployment is received from BLS for the reporting months of the loan data; states or months without a value are listed, and the date of retrieval is recorded.

AC-37 (IR-03): The weekly mortgage rate file from FRED is received for the reporting months of the loan data; weeks without a value are listed.

## 8. Data-Specific Requirements [M · Domain]

### 8.1 Data source inventory

| Source | Owner | Structure and format | Volume | Frequency / velocity | Delivery method | History available | Known quality issues |
|---|---|---|---|---|---|---|---|
| Origination sample, Release 48 | Freddie Mac | Text, no header; 31 columns [CONFIRM: ASM-09] | 50,000 loans per vintage; 150,000 in total | Quarterly release | Download after free registration | 2007, 2015 and 2020 vintages used | Placeholder codes, e.g. FICO 9999, DTI 999 |
| Performance sample, Release 48 | Freddie Mac | Text, no header; 35 columns [CONFIRM: ASM-09] | One row per loan per month; [count to be measured on load] | Quarterly release | Download after free registration | To 30 June 2026 | Status XX; unaudited; servicer errors possible; Borrower Assistance Plan filled only from January 2014 |
| Unemployment rate by state | BLS | One value per state per month | [to be measured on load] | Monthly | API, called once; the response is saved unchanged | [to be checked on load] | Values may be revised |
| 30-year mortgage rate, national | Freddie Mac survey, published through FRED | One value per week | [to be measured on load] | Weekly | Web download by hand; no API | [to be checked on load] | National only; must be converted to monthly |

### 8.2 Data requirements

| DR ID | Area | Requirement | Linked FR / BR | Priority |
|---|---|---|---|---|
| DR-01 | Data sources | Loan and economic data shall come only from the sources in §8.1, and loan data from Release 48 only. | FR-01, FR-08 | Must |
| DR-02 | Data ownership | Publishers own source data; STK-01 is responsible for all derived results. | BR-05 | Must |
| DR-03 | Structure and format | Loan files shall match the published layout; others are rejected. | FR-02 | Must |
| DR-04 | Volume and velocity | 150,000 loans and all their monthly records, processed in batch. | FR-01, NFR-01 | Must |
| DR-05 | Freshness | Results shall state the performance cut-off of 30 June 2026. No later refresh in the MVP. | NFR-05 | Must |
| DR-06 | Data quality | The rules in §8.3 shall run on every load. | FR-09 | Must |
| DR-07 | Retention | Raw files are kept unchanged in private storage for 12 months after the first MVP release. | NFR-04 | Must |
| DR-08 | Lineage | Every record shall keep its source file, release, vintage and load time. | FR-01, FR-10 | Must |
| DR-09 | Access | Raw and loan-level data shall be accessible to STK-01 only. | NFR-03 | Must |
| DR-10 | Privacy and governance | Data is de-identified. The terms prohibit redistribution and any linking to other information that identifies a person (REF-06). Economic data is joined by state and month only. | NFR-03 | Must |

### 8.3 Data quality rules

| Dimension | Rule | Threshold | Action if breached |
|---|---|---|---|
| Completeness | Loan identifier and reporting month are never missing | 100% | Quarantine record |
| Completeness | Each vintage has 50,000 distinct loans | 100% | Stop and investigate |
| Uniqueness | One origination record per loan; one performance record per loan per month | 100% | Quarantine duplicates |
| Validity | Column count matches the published layout | 100% | Reject file |
| Validity | No loss value for exit codes other than 02, 03, 09 and 15 | 100% | Report and investigate |
| Consistency | Every performance record has an origination record | 100% | Quarantine record |
| Consistency | The exit record is the loan's last record | 100% | Report and investigate |
| Consistency | Status rises by at most one step a month (BRL-06) | [set after profiling: ASM-05] | Report, do not correct |
| Consistency | Loss components add up to Actual Loss | [tolerance set after profiling: ASM-05] | Report and investigate |
| Timeliness | N/A: one fixed release, no scheduled delivery | N/A | N/A |
| Accuracy [O] | Default events checked by hand against source records | 20 of 20 loans | Review BRL-01 logic |

### 8.4 Business glossary [M · Domain]

| Term | Definition | Example |
|---|---|---|
| Delinquency | A situation where a borrower fails to make a required loan payment by its due date. Measured in days past due (DPD). | 0 DPD = current; 30 DPD = 30 days delinquent |
| Active loan | A loan with a monthly record in that month and no exit code (BRL-14) | 200 active loans, including 4 with status XX |
| Default | The first month a loan is 90+ days delinquent or exits with code 02, 03 or 09 (BRL-01) | Status reaches 03 in May: default in May |
| Credit event | A loan exit through third-party sale, short sale, charge-off or property disposition | Exit code 09 |
| Unresolved default | A defaulted loan that has not ended and has not recovered at the data cut-off (BRL-16) | Default in 2025, still 120 days late on 30 June 2026 |
| Critical check | A check in §8.3 whose action is Stop, Reject or Quarantine (KPI-01) | A file with a missing column is rejected |
| Cumulative default rate | Loans defaulted up to a loan age, as a share of the original number of loans (BRL-15) | 1,500 of 50,000 loans = 3% |
| Qualifying loss | An Actual Loss value on a loan that exited with code 02, 03 or 09 (BRL-03) | $28,000 under exit code 09 |
| Cure | A delinquent loan returns to current | 60 days late in March, current in April |
| Vintage | The year in which a group of loans was originated | 2007 vintage |
| Loan age | Months since the loan began | Month 36 |
| UPB | Unpaid principal balance: the principal still owed | $200,000 loan with $180,000 still owed |
| Actual Loss | The loss calculated by the publisher after proceeds, recoveries and costs | $28,000 (illustrative) |
| Loss severity | Actual Loss as a share of the balance at removal, for loans with a qualifying loss (BRL-04) | 14% (illustrative) |
| Average loss | Total Actual Loss divided by the number of loans with a qualifying loss (BRL-04) | $40,000 ÷ 2 loans = $20,000 |
| FICO | Credit score summarizing a borrower's credit history | 720 |
| LTV | Loan amount as a share of property value at origination | $200,000 ÷ $250,000 = 80% |
| Forbearance | An agreed pause or reduction of payments | Delinquency may rise with no later loss |
| Borrower Assistance Plan | Monthly attribute showing the relief plan a borrower is in: F forbearance, R repayment, T trial period. Empty means no plan or not applicable. | F in May 2020 |
| COVID-19 policy period | March 2020 to October 2023. October 2023 was the last month to enter a COVID-19 forbearance plan, not the month all plans ended. | Reporting month June 2021: inside |
| Low observations | A mark on a result based on fewer than 100 loans in its denominator (BRL-10) | 5 of 45 loans = 11.11%, marked |
| Public version | Results shared with other people, with small values hidden (BRL-18) | A portfolio page or public repository |

## 9. Scope Definition [M · Framing]

### 9.1 Scope by layer

| Layer | In scope | Out of scope |
|---|---|---|
| Business scope | Historical risk monitoring of sampled Freddie Mac loans, vintages 2007, 2015 and 2020 | Other lenders and countries; lending decisions; accounting provisions (IFRS 9 / GAAP) |
| Product scope | PC-01 to PC-05; roles in §6.2 | PD, LGD, EAD and expected loss; DTI and geographic loss segments; machine learning prediction |
| Software scope | FR-01 to FR-18; IR-01 to IR-03; Release 48 only | Multiple releases and incremental updates; full Standard Dataset; real-time processing; historical versions of economic data |

### 9.2 Features in and out of scope [O]

| Feature | In / Out | Requirement IDs | Reason | Planned later? |
|---|---|---|---|---|
| Portfolio, default and loss measures | In | PC-01, PC-02, PC-03 | Core to OBJ-02 | — |
| State-month economic view | In | PC-04 | Named as essential in research §10.5 | — |
| Multiple releases and incremental updates | Out | — | One release avoids the Release 47 layout and sign changes | Yes, next phase |
| PD, LGD, EAD, expected loss | Out | — | Depend on verified default and loss records | Yes, after multi-release |
| DTI and geographic loss segments | Out | — | FICO and LTV first, to limit scope | Yes |
| Full Standard Dataset; ALFRED | Out | — | Listed as optional in research §10.5 | Optional |
| Real-time processing | Out | — | Sources publish in batches | No |

### 9.3 Assumptions, dependencies and constraints

| ID | Type (Assumption / Dependency / Constraint / Risk) | Description | Owner | Needed by / status |
|---|---|---|---|---|
| ASM-01 | Assumption | The six FICO × LTV groups in BRL-08 follow the Federal Reserve model (REF-01). Its loss rates are stress-scenario results for a different portfolio and are not targets for this project. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-02 | Assumption | Vintages are compared at loan age 60 months. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-03 | Assumption | The 100-loan limit is a project choice, used only to mark rates (BRL-10). | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-04 | Assumption | Seasonally adjusted state unemployment is used, and weekly mortgage rates are averaged by month. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-05 | Assumption | The tolerance for loss components against Actual Loss, and the threshold for status rising by more than one step a month, are set from the data, not guessed. | Fajri | Open: after profiling |
| ASM-06 | Assumption | The run-time limit is set from the first full run. | Fajri | Open: after first run |
| ASM-07 | Assumption | The MVP target date is set no later than one week after the loan and economic data are loaded. | Fajri | Rule confirmed by owner, 2026-12-31; date open until data is loaded |
| ASM-08 | Assumption | The business problem and personas come from the research report, not from interviews. | Fajri | Accepted for a portfolio project |
| ASM-09 | Assumption | Column counts of 31 and 35 were derived from the published layout, not stated as totals. | Fajri | Open: verify on load |
| ASM-10 | Assumption | Raw files are kept for 12 months after the first MVP release, so published figures can be reproduced (DR-07). This is a project choice. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-11 | Assumption | The owner does all project work alone, and AI assistance is disclosed as written in §1. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-12 | Assumption | Loans in forbearance count as defaults only when they meet BRL-01; resulting losses are reported separately (BRL-09). | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-13 | Assumption | Manual test sizes: 20 loans for AC-14, five figures for AC-05, one month per vintage for AC-01. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-14 | Assumption | Defaults during forbearance follow BRL-11, and the COVID-19 policy period follows BRL-12. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-15 | Assumption | Yearly default and loss figures use the year of the default month (BRL-13). | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-16 | Assumption | Denominators, qualifying loss, default outcomes and loss after forbearance follow BRL-03, BRL-04 and BRL-14 to BRL-17. | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-17 | Assumption | Loans with status RA are left out of the monthly denominator, like XX, and shown separately (BRL-14). | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-18 | Assumption | A defaulted loan that has not ended and has status RA or XX at the data cut-off is counted as unresolved and shown separately within that total (BRL-16). | Fajri | Confirmed by owner, 2026-12-31 |
| ASM-19 | Assumption | The 10-loan limit for the public version is a project choice, not a limit set by the publisher (BRL-18). | Fajri | Confirmed by owner, 2026-12-31 |
| DEP-01 | Dependency | Freddie Mac registration and download of Release 48 sample files | Fajri | 2027-01-08 / Open |
| DEP-02 | Dependency | Free registration key for the BLS API, and retrieval of the state unemployment series | Fajri | 2027-01-08 / Open |
| DEP-03 | Dependency | Download of the FRED mortgage rate file by hand | Fajri | 2027-01-08 / Open |
| CON-01 | Constraint | The terms prohibit giving the dataset or products derived from it to third parties. Noncommercial academic or research results are allowed within the limits in BRL-07 (REF-06). | Fajri | In force |
| CON-02 | Constraint | The dataset is not authorized for mapping to Freddie Mac mortgage-backed securities data (REF-06). This project does no such mapping. | Fajri | In force |
| CON-03 | Constraint | FRED terms do not allow content taken through the API to be stored without written consent (REF-09). The FRED API is therefore not used. The mortgage rate is copyrighted by Freddie Mac, so its source is cited wherever it is shown. | Fajri | In force |
| RSK-01 | Risk | The 2020 vintage may have too few realized losses for segment results. Always show loan counts and the low-observations mark (BRL-10). | Fajri | Open |
| RSK-02 | Risk | Results describe loans acquired by Freddie Mac, not all US mortgages. State this in every report. | Fajri | Open |
| RSK-03 | Risk | Readers may take an economic association as a cause. State that it is not proof. | Fajri | Open |
| RSK-04 | Risk | Loans from the 2015 vintage reach month 60 around 2020, so their default rate may include COVID-period effects. Show forbearance figures beside it. | Fajri | Open |
| RSK-05 | Risk | Forbearance cannot be identified before January 2014, so the 2007 vintage cannot be fully compared on this point (REF-02). | Fajri | Open |
| RSK-06 | Risk | October 2023 may be misread as the end of all COVID-19 forbearance. The last plans were scheduled to end within a year (REF-03), and plans agreed before 1 November 2023 stayed in place (REF-04). Code F after October 2023 may therefore still be a COVID-19 plan; the data does not show which. | Fajri | Open |
| RSK-07 | Risk | Losses for recent default years are incomplete, because some defaulted loans have not finished their resolution by 30 June 2026. Show how many defaults are still unresolved (FR-17). | Fajri | Open |
| RSK-08 | Risk | The main loss total leaves out code 15 losses, so it may understate the full loss. Show the code 15 loss on a separate line beside it. | Fajri | Open |
| RSK-09 | Risk | A public portfolio page could be seen as commercial use, or the terms could change. Present it as noncommercial research, and check the terms before each release. | Fajri | Open |
| RSK-10 | Risk | FRED allows downloads for personal, noncommercial use, but its terms also restrict storing content, and do not explain how the two fit together (REF-09). Keep the file private and never share it. If this must be certain, ask the bank for written consent or take the rate from the Freddie Mac archive. | Fajri | Open |
| RSK-11 | Risk | BLS revises past unemployment values, so a new API call can change results. Runs read the saved response; a new call is made only on the owner's decision (NFR-02). | Fajri | Open |
| RSK-12 | Risk | Freddie Mac changed the mortgage rate survey method on 17 November 2022, so rates before and after that date are not fully comparable. State this beside the figure. | Fajri | Open |

## 10. Requirements Prioritization [M]

| Priority (MoSCoW) | Meaning |
|---|---|
| Must | The release fails its purpose without it |
| Should | Important, but a workaround exists for this release |
| Could | Valuable if time allows |
| Won't (this release) | Agreed out of this release; recorded in §9.2 |

| Requirement ID | Priority | Rationale | Agreed by | Date |
|---|---|---|---|---|
| BR-01, PC-01, FR-06 | Must | Without delinquency there is no portfolio monitoring | STK-01 | 2026-12-31 |
| BR-02, PC-02, FR-04, FR-16, FR-17 | Must | Default is the base for loss and all later estimates | STK-01 | 2026-12-31 |
| BR-03, PC-03, FR-05, FR-07, FR-15 | Must | Realized loss is the core business question | STK-01 | 2026-12-31 |
| BR-06, FR-11, FR-12 | Must | Owner decision: defaults during forbearance must not be mistaken for losses | STK-01 | 2026-12-31 |
| FR-14 | Should | Owner decision: yearly forbearance figures can be read without the policy-period label | STK-01 | 2026-12-31 |
| FR-18 | Must | Owner decision: public results must not reveal a single loan | STK-01 | 2026-12-31 |
| BR-04, PC-04, FR-08, FR-13 | Must | The research names it as essential for the first project. If time is short, BR-04, PC-04 and FR-08 are the next to move to Should | STK-01 | 2026-12-31 |
| BR-05, FR-01, FR-02, FR-03, FR-09, FR-10 | Must | Every figure depends on correct, traceable data | STK-01 | 2026-12-31 |
| DR-01 to DR-10 | Must | They define permitted use and make results checkable | STK-01 | 2026-12-31 |
| NFR-02 to NFR-05, IR-01 to IR-03 | Must | Results must be repeatable, protected, traceable and built on the named sources | STK-01 | 2026-12-31 |
| NFR-01 | Should | A slow run still gives correct results | STK-01 | 2026-12-31 |
| PC-05 | Should | Stored check results can be read directly until a view exists | STK-01 | 2026-12-31 |

## 11. Requirements Traceability Matrix [M · Framing]

| Business objective | Business requirement | Product capability | Software requirement(s) | Acceptance criteria | Status |
|---|---|---|---|---|---|
| OBJ-01 | BR-05 | PC-05 | FR-01, FR-02, FR-03, FR-09, FR-10, FR-18; NFR-01 to NFR-04; DR-01 to DR-04, DR-06 to DR-10; IR-01 | AC-05, AC-10 to AC-13, AC-19 to AC-22, AC-31, AC-32, AC-34, AC-36 | Approved |
| OBJ-02 | BR-01 | PC-01 | FR-01, FR-03, FR-06, FR-13; NFR-05; DR-05 | AC-01, AC-06, AC-16, AC-26, AC-33 | Approved |
| OBJ-02 | BR-02 | PC-02 | FR-04, FR-07, FR-13, FR-16, FR-17; NFR-05 | AC-02, AC-07, AC-14, AC-17, AC-26, AC-29, AC-30, AC-33 | Approved |
| OBJ-02 | BR-03 | PC-03 | FR-03, FR-05, FR-07, FR-13, FR-15; NFR-05 | AC-03, AC-08, AC-15, AC-17, AC-26, AC-28, AC-33 | Approved |
| OBJ-02 | BR-06 | PC-02 | FR-04, FR-05, FR-11, FR-12, FR-14 | AC-23, AC-24, AC-25, AC-27 | Approved |
| OBJ-03 | BR-04 | PC-04 | FR-08, FR-13; NFR-05; DR-01; IR-02, IR-03 | AC-04, AC-09, AC-18, AC-26, AC-33, AC-35, AC-37 | Approved |

## 12. Requirements Completion Checklist [M]

Approve every item before technical design begins. Approved by the owner on 2026-12-31 with one open item.

- ☑ The problem brief (§2) states the problem, its cost and its evidence, and names no tool.
- ☑ The reframing log (§2.3) shows how the first request changed, and why.
- ☑ At least three domain notes (§2.5) lead to a consequence for the data.
- ☑ Every requirement has an ID, a source stakeholder or parent, and a priority.
- ☑ Business, product and software requirements are kept in separate layers; no technology choices appear in them.
- ☑ Every software requirement is testable and has an acceptance criterion.
- ☑ Every objective has at least one KPI with a baseline, target and data source.
- ☑ Business rules are stated with their authority and an example.
- ☑ Every control (CTL) names the risk it covers and links to a requirement.
- ☐ Applicable data requirements and quality thresholds are defined; others are marked N/A with a reason. Open: two thresholds in §8.3 are set after profiling (ASM-05).
- ☑ Scope is defined for all three layers, with out-of-scope reasons.
- ☑ The traceability matrix has no orphan objectives or requirements.
- ☑ Dependencies have owners and dates.
- ☑ Version 1.0 (the requirements baseline) is recorded with who really reviewed it. Reviewed by the owner only, 2026-12-31.
**Handoff to Technical Design**

| Item | IDs | Location |
|---|---|---|
| Software requirements | FR, NFR, IR | §7 |
| Data requirements and quality rules | DR | §8 |
| Business rules for transformation logic | BRL | §5.3 |
| Controls to implement and test | CTL | §5.5 |
| Acceptance criteria (basis for test cases) | AC | §5–7 |
| KPIs to monitor in production | KPI | §4 |
| Software scope | — | §9.1 |

## 13. References

External sources behind the rules and definitions in this document.

| REF ID | Source | Supports | Used in | Checked |
|---|---|---|---|---|
| REF-01 | Board of Governors of the Federal Reserve System. 2024 Supervisory Stress Test Methodology: Modeled Loss Rates. March 2024. [Open source](https://www.federalreserve.gov/publications/2024-march-supervisory-stress-test-methodology-modeled-loss-rates.htm) | Six FICO × LTV groups (Table 30) | BRL-08, ASM-01 | Read 2026-12-31 |
| REF-02 | Freddie Mac. Single-Family Loan-Level Dataset General User Guide. [Open source](https://www.freddiemac.com/fmac-resources/research/pdf/user_guide.pdf) | Borrower Assistance Plan: code F, filled from January 2014 | BRL-11, FR-11, RSK-05 | Read 2026-12-31 |
| REF-03 | Contat, J. C., Doerner, W. M., Seiler, M. J., Weiner, S. Individual Borrower Motivations Surrounding Mortgage Forbearance Take-Up and Exit. FHFA Working Paper 24-11, December 2024, revised January 2025. [Open source](https://www.fhfa.gov/document/wp2411.pdf) | Start in March 2020 (p. 1); last entry month October 2023 and last plans ending within a year (§2.1, pp. 4–5) | BRL-12, RSK-06 | Read 2026-12-31 |
| REF-04 | Freddie Mac. Guide Bulletin 2023-17, Servicing Updates. 9 August 2023. [Open source](https://guide.freddiemac.com/app/guide/bulletin/2023-17) | COVID-19 forbearance requirements retired for evaluations, including extensions, from 1 November 2023; plans agreed before that date stay in place | BRL-12, RSK-06 | Read 2026-12-31 (text supplied by the owner from the official page) |
| REF-05 | FHFA. FHFA Extends COVID-19 Forbearance Period and Foreclosure and REO Eviction Moratoriums. News release, 25 February 2021. [Open source](https://www.fhfa.gov/news/news-release/fhfa-extends-covid-19-forbearance-period-and-foreclosure-and-reo-eviction-moratoriums) | Forbearance of up to 18 months for borrowers in a plan on 28 February 2021 | §2.5 | Read 2026-12-31 |
| REF-06 | Freddie Mac. Terms and Conditions for Single-Family Loan-Level Dataset. [Open source](https://capitalmarkets.freddiemac.com/crt/docs/pdfs/fre_terms_conditions_sflld.pdf) | Permitted use, limits on publishing results, and the bans on redistribution, identification and securities mapping | BRL-07, CTL-05, NFR-03, DR-10, CON-01, CON-02, RSK-09 | Read 2026-12-31 (version last updated 3 November 2025; text supplied by the owner) |
| REF-07 | Banking & Finance Dataset Research and Evaluation. The owner's research report. | Business problem, data profile and project blueprint | §2, §8, §9 | Read 2026-12-31 |
| REF-08 | US Bureau of Labor Statistics. Linking and Copyright Information (www.bls.gov/bls/linksite.htm) and Public Data API FAQs (www.bls.gov/developers/api_faqs.htm). | BLS material is in the public domain; API limits | IR-02, DEP-02 | Summary checked 2026-12-31; owner to read the page |
| REF-09 | Federal Reserve Bank of St. Louis. FRED Terms of Use (fred.stlouisfed.org/legal). | Personal, noncommercial download; limits on storing content and on the API | IR-03, CON-03, RSK-10 | Summary checked 2026-12-31; owner to read the page |
