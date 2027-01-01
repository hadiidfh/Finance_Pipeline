# Report guide: six pages in Power BI

**Status:** the pages have not been built. This guide says what each page shows, from which columns, and how to check it. The owner builds the pages in Power BI Desktop and compares them with the checklists.

**One rule for every visual:** the report shows stored values and never calculates a rate, an average or a total itself. The measures in section 2 return an empty value when a visual mixes several rows, so a wrong filter cannot produce a wrong number.

## 1. Import

1. Run the pipeline. The files are in `export/private/` and `export/public/` (see the [README](../README.md)).
2. Copy one of the two folders to Windows, for example to `C:\credit-risk\private`. Never put the private folder into a place that is shared.
3. In Power BI Desktop: *Get data* → *Parquet*, once for each file. Keep the file name as the table name. Do not change types: numbers are decimal, dates are dates.
4. Add a table for the slicer of the vintage. *Modeling* → *New table*:

   ```text
   vintages = DISTINCT(agg_exit[vintage])
   ```

5. Make these relationships, all "one to many" with one filter direction. Remove those that Power BI made by itself.

   | One | Many |
   |---|---|
   | `vintages[vintage]` | `vintage` of `agg_delinquency_month`, `agg_default_curve`, `agg_loss_segment`, `agg_exit`, `agg_default_outcome`, `agg_forbearance_year` |
   | `dim_month[month_key]` | `month_key` of `agg_delinquency_month`, `agg_state_month` |
   | `dim_segment[segment_key]` | `segment_key` of `agg_default_curve`, `agg_loss_segment` |
   | `dim_state[state_key]` | `state_key` of `agg_state_month` |
   | `dim_exit_code[exit_code]` | `exit_code` of `agg_exit` |

6. Sort `dim_segment[segment_name]` by `segment_key` (*Column tools* → *Sort by column*).

For the public report, import `export/public/` instead. The tables are called `pub_...`, and each has the extra column `is_hidden`. Do not import both folders into one file. The months of the public tables start when 10 or more loans are active, so the sample starts in January 2007 there, and in December 2006 in the private tables (decision log, D31).

## 2. Measures

One pattern for all stored values. Example:

```text
Rate 30+ (loans) =
CALCULATE(
    SELECTEDVALUE(agg_delinquency_month[value]),
    agg_delinquency_month[measure] = "rate_30_plus_loans"
)
```

Make one for each name in the column "Measure" of the pages below. For the number of loans behind a value and the mark, use the same pattern:

```text
Loans behind rate 30+ =
CALCULATE(
    SELECTEDVALUE(agg_delinquency_month[loans_behind]),
    agg_delinquency_month[measure] = "rate_30_plus_loans"
)

Low observations 30+ =
IF(
    CALCULATE(
        SELECTEDVALUE(agg_delinquency_month[low_observations]),
        agg_delinquency_month[measure] = "rate_30_plus_loans"
    ),
    "Low observations"
)
```

In the public report, a hidden value must not look like a missing one:

```text
Total loss (text) =
VAR hidden = CALCULATE(SELECTEDVALUE(pub_loss_segment[is_hidden]), pub_loss_segment[measure] = "total_loss")
VAR amount = CALCULATE(SELECTEDVALUE(pub_loss_segment[value]), pub_loss_segment[measure] = "total_loss")
RETURN IF(hidden, SELECTEDVALUE(run_info[hidden_text]), FORMAT(amount, "$#,0"))
```

## 3. On every page

Put these into a footer. All of them are columns of `run_info`, so they change with the data (NFR-05, RSK-02):

- `scope_text`
- Release (`release`), data cut-off (`data_cut_off`), run (`run_id`)
- `low_observations_text`
- The text of the page, named below

## 4. The pages

### 4.1 Portfolio (AC-06)

Slicers: vintage (one choice), month (`dim_month[month_key]`). Text: `delinquency_text`.

| Visual | Table | Measure |
|---|---|---|
| Card: active loans | `agg_delinquency_month` | `active_loans` |
| Card: active balance | | `active_balance` |
| Cards: 30+ and 90+ by loans, with loans behind and mark | | `rate_30_plus_loans`, `rate_90_plus_loans` |
| Cards: 30+ and 90+ by balance | | `rate_30_plus_balance`, `rate_90_plus_balance` |
| Cards: status not available, property acquired | | `loans_xx`, `loans_ra` |
| Line chart over all months, one line for each vintage | | `rate_30_plus_loans`, a second chart with `rate_90_plus_loans` |

### 4.2 Default (AC-07)

Slicers: segment (`dim_segment[segment_name]`, starts with "All"). Text: `default_text`.

| Visual | Table | Fields |
|---|---|---|
| Line chart: curve | `agg_default_curve` | x: `loan_age`, y: `cumulative_default_rate`, one line for each vintage. Show ages with `age_complete` = false in a lighter colour |
| Table: comparison at age 60 | `agg_default_curve`, filter `loan_age` = 60 | Vintage, `value`, `denominator` (original loans), `unresolved_defaults`, `loans_below_age`, `late_entry_loans`, `low_observations` |
| Bar chart: how loans ended | `agg_exit` | `dim_exit_code[exit_name]`, `value`, by vintage |
| Table: what became of the defaults | `agg_default_outcome` | `default_year`, `outcome`, `value` |

Write under the comparison: "Loans that cannot be 60 months old yet stay in the number of original loans. Their number is shown beside the rate."

### 4.3 Loss (AC-08)

Slicers: vintage, segment. Text: `loss_text`. Filter of the first four rows: `loss_type` = `main`.

| Visual | Table | Measure |
|---|---|---|
| Card: total loss | `agg_loss_segment` | `total_loss` |
| Card: average loss, with mark | | `average_loss` |
| Card: severity, with mark | | `severity` |
| Cards: loans with a loss, credit exits without a published loss | | `loans_with_loss`, `credit_exits_without_loss` |
| A line of its own: whole loan sales | `loss_type` = `code 15` | `total_loss`, `loans_with_loss` |
| Bar chart: all segments of one vintage | `segment_key` > 0 | `total_loss`, and a second chart with `severity` |

### 4.4 Forbearance (AC-23)

Slicers: vintage. Text: `forbearance_text`.

| Visual | Table | Measure |
|---|---|---|
| Column chart: loans in forbearance by calendar year | `agg_forbearance_year`, group `in forbearance` | `loans_in_forbearance`, and `loans_in_forbearance_covid_period` beside it |
| Matrix: year of default × group | groups `during forbearance`, `outside forbearance`, `not available` | `defaults`, `defaults_led_to_loss`, `net_loss` |

Years before 2014 are empty in the first chart. Write "not available before January 2014", not 0.

### 4.5 State and economy (AC-09)

Slicers: state, month. Text: `economy_text`. All vintages together.

| Visual | Table | Measure |
|---|---|---|
| Line chart over months | `agg_state_month` | `rate_30_plus_loans`, `rate_90_plus_loans` |
| Line chart below it, same months | | `unemployment_rate`, `mortgage_rate` |
| Table for the chosen month | | The four measures and `active_loans`, with mark |

Use two charts, not one chart with two axes: two axes suggest a connection that the data does not prove (RSK-03). An empty unemployment rate means that nothing was published: October 2025, and Guam, Puerto Rico and the Virgin Islands.

### 4.6 Data quality (AC-10)

Private report only.

| Visual | Table | Fields and filter |
|---|---|---|
| Table: KPIs | `dq_result` | `kind` = `kpi`: `name`, `passed`, `detail` |
| Table: checks | | `kind` = `check`: `layer`, `name`, `rule`, `vintage`, `severity`, `passed`, `detail` |
| Matrix: rows per tag and vintage | | `kind` = `tag`: `name`, `vintage`, sum of `failed` |
| Table: quarantine | | `kind` = `quarantine`: `name`, `vintage`, `failed` |
| Table: compared totals | `reconciliation_result` | `control`, `name`, `item`, `vintage`, `left_value`, `right_value`, `difference` |
| Table: source files | `run_input` | `source_file`, `checksum`, `loaded_by_run_id`, `rows` |
| Table: steps | `run_log` | `task`, `status`, `started_at`, `duration_seconds` |

## 5. Check the pages

### First with made-up data

Build the pages with the export of the made-up data. These numbers were worked out by hand for the test data, not by the pipeline. **They are simulated and say nothing about real mortgages.**

| Page | Choose | Must show | Shown? |
|---|---|---|---|
| Portfolio | 2015, June 2016 | 200 active loans; 30+ by loans 7.18%; 90+ by loans 1.54%; 4 not available; 1 acquired property; 195 loans behind the rates | |
| Loss | 2007, All | Total loss $143,500; average $11,038.46; severity 7.88%; 13 loans with a loss | |
| Loss | 2015, All | Total loss $69,000; average $23,000; severity 14.68%; code 15 on its own line with $20,000 | |
| Forbearance | 2015, default year 2020 | 1 default outside forbearance, net loss $35,000, although the loss came in 2022 | |
| Forbearance | 2020, calendar year 2024 | 1 loan in forbearance, 0 of them in the COVID-19 period | |
| State and economy | Texas, March 2021 | Unemployment 6.9%; mortgage rate 3.08% | |
| State and economy | Puerto Rico, March 2021 | Unemployment empty | |

### Then with the real export

Take the numbers from the export, not from another page. This prints one table without loan data:

```bash
python - <<'PY'
import os
import pyarrow.parquet as pq
folder = os.path.expanduser("~/.crp/dev/main/export/private")
rows = pq.read_table(f"{folder}/agg_loss_segment.parquet", filters=[("segment_key", "=", 0)]).to_pylist()
for row in sorted(rows, key=lambda row: (row["vintage"], row["loss_type"], row["measure"])):
    few = "  FEWER THAN 10 LOANS: do not copy this number anywhere" if 0 < row["loans_behind"] < 10 else ""
    print(row["vintage"], row["loss_type"], row["measure"], row["value"], few)
PY
```

| Page | What to compare | Result |
|---|---|---|
| All pages | Release 48, cut-off 30 June 2026, the same run on every page | |
| Portfolio | One month for each vintage: active loans, balance, four rates | |
| Default | The rate at age 60 for three vintages and two segments; the bars of "how loans ended" add up to the original loans | |
| Loss | All values of "All" for each vintage; the segments add up to it | |
| Forbearance | One year for each vintage; the three groups add up to the defaults of the outcome table | |
| State and economy | Two states in two months | |
| Data quality | 14 steps and the row `whole run` succeeded; KPI-01 is 100% | |
| Public report | Hidden values show the text "hidden: too few loans", never 0 or empty | |
