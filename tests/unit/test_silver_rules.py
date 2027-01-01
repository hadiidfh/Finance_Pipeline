"""The limits of the tag rules: the last value that is allowed and the first one that is not (build specification §7.4).

Every case is one loan. All cases of a table are cleaned together, because one Spark job is much faster than forty.
"""

from collections import defaultdict

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from conftest import context_in
from crp.common.context import Context
from crp.silver.origination import clean_origination
from crp.silver.parse import typed_lines
from crp.silver.performance import clean_performance
from crp.silver.quarantine import find_problems, usable_rows
from crp.silver.rules import load_rules
from source_lines import bronze_rows, loan_id, source_line

INSURED = {"mi_pct": 25}
# Case -> fields that differ from a clean loan, expected tags. "vintage" and "quarter" are not fields.
ORIGINATION = {
    "clean": ({}, []),
    "LTV 5": ({"ltv": 5}, ["LTV_OUT_OF_RANGE"]),
    "LTV 6": ({"ltv": 6}, []),
    "LTV 105": ({"ltv": 105, "cltv": 105, **INSURED}, []),
    "LTV 106": ({"ltv": 106, "cltv": 106, **INSURED}, ["LTV_OUT_OF_RANGE"]),
    "CLTV 200": ({"cltv": 200}, []),
    "CLTV 201": ({"cltv": 201}, ["LTV_OUT_OF_RANGE"]),
    "LTV 106 before the wide range": (
        {"vintage": 2018, "quarter": 1, "ltv": 106, "cltv": 106, **INSURED},
        ["LTV_OUT_OF_RANGE"],
    ),
    "LTV 106 in the wide range": ({"vintage": 2018, "quarter": 2, "ltv": 106, "cltv": 106, **INSURED}, []),
    "LTV 0 in the wide range": ({"vintage": 2018, "quarter": 2, "ltv": 0}, ["LTV_OUT_OF_RANGE"]),
    "LTV 300 of a HARP loan": ({"ltv": 300, "cltv": 300, "harp_indicator": "Y"}, []),
    "LTV 80 without insurance": ({"ltv": 80, "cltv": 80}, []),
    "LTV 81 without insurance": ({"ltv": 81, "cltv": 81}, ["MI_EXPECTED"]),
    "LTV 81 of a HARP loan": ({"ltv": 81, "cltv": 81, "harp_indicator": "Y"}, []),
    "CLTV equal to LTV": ({"cltv": 75}, []),
    "CLTV below LTV": ({"cltv": 74}, ["CLTV_BELOW_LTV"]),
    "rate 0": ({"orig_rate": "0.000"}, ["RATE_INVALID"]),
    "rate 0.001": ({"orig_rate": "0.001"}, []),
    "rate 12": ({"orig_rate": "12.000"}, []),
    "rate 12.001": ({"orig_rate": "12.001"}, ["RATE_INVALID"]),
    "balance 0": ({"orig_upb": 0}, []),
    "balance below 0": ({"orig_upb": -1}, ["UPB_NEGATIVE"]),
    "DTI not available": ({"dti": 999}, ["DTI_MISSING"]),
    "DTI of a HARP loan": ({"dti": 999, "harp_indicator": "Y"}, ["DTI_NOT_APPLICABLE"]),
    "term one month short": ({"orig_term": 359}, ["TERM_DATE_MISMATCH"]),
    "maturity before the first payment": (
        {"first_payment_date": 203703, "orig_term": 0},
        ["TERM_DATE_MISMATCH"],
    ),
    "territory without series": ({"state": "PR"}, ["STATE_NO_SERIES"]),
    "year of another vintage": ({"loan_id": loan_id(500, year=8)}, ["INVALID_LOAN_ID"]),
    "quarter 5": ({"loan_id": loan_id(501, quarter=5)}, ["INVALID_LOAN_ID"]),
    "all codes for not available": (
        {"fico": 9999, "ltv": 999, "cltv": 999, "dti": 999, "mi_pct": 999, "units": 99, "num_borrowers": 99}
        | {"first_time_homebuyer": 9, "occupancy": 9, "channel": 9, "loan_purpose": 9, "property_type": 99}
        | {"postal_code": "000", "msa": ""},
        ["FICO_MISSING", "DTI_MISSING", "LTV_MISSING", "CLTV_MISSING"],
    ),
}

LOSS = {"exit_code": "09", "actual_loss": 5000, "removal_upb": 50000, "net_sales_proceeds": -45000, "status_code": "03"}
GONE = {"current_upb": 0, "interest_bearing_upb": 0}
# Case -> one entry per month: month, other fields, expected tags.
PERFORMANCE = {
    "clean": [(200703, {}, []), (200704, {}, [])],
    "parts differ by 1,000 at age 6": [(200703, {"source_loan_age": 6, "interest_bearing_upb": 199000}, [])],
    "parts differ by 1,000.01 at age 6": [
        (200703, {"source_loan_age": 6, "interest_bearing_upb": "198999.99"}, ["UPB_PARTS_MISMATCH"])
    ],
    "parts differ by 0.01 at age 7": [(200703, {"source_loan_age": 7, "interest_bearing_upb": "199999.99"}, [])],
    "parts differ by 0.02 at age 7": [
        (200703, {"source_loan_age": 7, "interest_bearing_upb": "199999.98"}, ["UPB_PARTS_MISMATCH"])
    ],
    "first record 12 months after the first payment": [(200803, {}, [])],
    "first record 13 months after the first payment": [(200804, {}, ["LATE_ENTRY"])],
    "exit in March 2026 without a loss": [
        (200703, {}, []),
        (202603, LOSS | GONE | {"actual_loss": ""}, ["LOSS_MISSING_UNEXPLAINED", "MONTH_GAP"]),
    ],
    "exit in April 2026 without a loss": [
        (200703, {}, []),
        (202604, LOSS | GONE | {"actual_loss": ""}, ["LOSS_MISSING_EXPLAINED", "MONTH_GAP"]),
    ],
    "exit in June 2026 without a loss": [
        (200703, {}, []),
        (202606, LOSS | GONE | {"actual_loss": ""}, ["LOSS_MISSING_EXPLAINED", "MONTH_GAP"]),
    ],
    "loss parts differ by 0.01": [(200703, LOSS | GONE | {"actual_loss": "5000.01"}, [])],
    "loss parts differ by 0.02": [(200703, LOSS | GONE | {"actual_loss": "5000.02"}, ["LOSS_PARTS_MISMATCH"])],
    "loss with exit code 15": [(200703, LOSS | GONE | {"exit_code": "15"}, [])],
    "loss with exit code 01": [(200703, LOSS | GONE | {"exit_code": "01"}, ["LOSS_WRONG_CODE"])],
    "loss without an exit code": [(200703, LOSS | {"exit_code": ""}, ["LOSS_WRONG_CODE"])],
    "exit date 1 month apart": [(200703, GONE | {"exit_code": "01", "exit_date": 200702}, [])],
    "exit date 2 months apart": [(200703, GONE | {"exit_code": "01", "exit_date": 200701}, ["EXIT_DATE_DIFF"])],
    "plan in December 2013": [(200703, {}, []), (201312, {"assistance_plan": "F"}, ["PLAN_BEFORE_2014", "MONTH_GAP"])],
    "plan in January 2014": [(200703, {}, []), (201401, {"assistance_plan": "F"}, ["MONTH_GAP"])],
    "one step a month": [(200703, {"status_code": "01"}, []), (200704, {"status_code": "02"}, [])],
    "two steps in one month": [(200703, {}, []), (200704, {"status_code": "02"}, ["STATUS_JUMP"])],
    "two steps across a missing month": [(200703, {}, []), (200705, {"status_code": "02"}, ["MONTH_GAP"])],
    "from XX to 03": [(200703, {"status_code": "XX"}, []), (200704, {"status_code": "03"}, [])],
    "from 05 back to 00": [(200703, {"status_code": "05"}, []), (200704, {}, [])],
    "row after the exit": [
        (200703, GONE | {"exit_code": "01"}, []),
        (200704, {}, ["ROW_AFTER_EXIT"]),
        (200705, {}, ["ROW_AFTER_EXIT"]),
    ],
    "balance 0 on the exit row": [(200703, GONE | {"exit_code": "01"}, [])],
    "balance 0 while active": [(200703, GONE, ["UPB_ZERO_ACTIVE"])],
    "source age restarts": [
        (200703, {"source_loan_age": 1}, []),
        (200704, {"source_loan_age": 1, "modification_flag": "Y"}, ["SOURCE_AGE_RESTARTED"]),
        (200705, {"source_loan_age": 2, "modification_flag": "P"}, []),
    ],
}


@pytest.fixture(scope="module")
def cleaned(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    """Return the tags of every case, as Silver would store them."""
    ctx: Context = context_in(tmp_path_factory.mktemp("rules"))
    names = {}

    def lines() -> list[tuple[int, str]]:
        found = []
        for number, (case, (fields, _)) in enumerate(ORIGINATION.items()):
            vintage, quarter = fields.get("vintage", 2007), fields.get("quarter", 1)
            own = {name: value for name, value in fields.items() if name not in ("vintage", "quarter")}
            own.setdefault("loan_id", loan_id(number, vintage % 100, quarter))
            names[own["loan_id"]] = case
            found.append((vintage, source_line("origination", **own)))
        for number, case in enumerate(PERFORMANCE, start=1000):
            names[loan_id(number)] = case
            found.append((2007, source_line("origination", loan_id=loan_id(number))))
        return found

    loans = clean_origination(
        usable_rows(
            find_problems(typed_lines(bronze_rows(spark, "origination", lines()), "origination"), "origination")
        )
    ).cache()
    months = [
        (2007, source_line("performance", loan_id=loan_id(number), report_month=month, **fields))
        for number, history in enumerate(PERFORMANCE.values(), start=1000)
        for month, fields, _ in history
    ]
    typed = typed_lines(bronze_rows(spark, "performance", months), "performance")
    performance = clean_performance(usable_rows(find_problems(typed, "performance", loans)), loans, ctx.settings)
    tags = {"origination": {}, "performance": defaultdict(list)}
    for row in loans.collect():
        tags["origination"][names[row["loan_id"]]] = row
    for row in performance.orderBy("loan_id", "report_month").collect():
        tags["performance"][names[row["loan_id"]]].append(row)
    loans.unpersist()
    return tags


@pytest.mark.parametrize("case", ORIGINATION)
def test_limits_of_origination_rules(case: str, cleaned: dict[str, dict]) -> None:
    assert cleaned["origination"][case]["error_tags"] == ORIGINATION[case][1]


@pytest.mark.parametrize("case", PERFORMANCE)
def test_limits_of_performance_rules(case: str, cleaned: dict[str, dict]) -> None:
    assert [row["error_tags"] for row in cleaned["performance"][case]] == [tags for _, _, tags in PERFORMANCE[case]]


@pytest.mark.tc(13)
def test_codes_for_not_available_become_empty_with_a_reason(cleaned: dict[str, dict]) -> None:
    row = cleaned["origination"]["all codes for not available"].asDict()
    coded = [name.removesuffix("_missing_reason") for name, value in row.items() if value == "not_available"]
    assert sorted(coded) == sorted(
        "fico ltv cltv dti mi_pct units num_borrowers first_time_homebuyer occupancy channel loan_purpose "
        "property_type postal_code".split()
    )
    assert [name for name in coded if row[name] is not None] == []
    assert (row["msa"], row["msa_missing_reason"]) == (None, "not_msa_or_unknown")
    # A loan without a code has no reason at all.
    clean = cleaned["origination"]["clean"].asDict()
    assert [name for name, value in clean.items() if name.endswith("_missing_reason") and value is not None] == []


@pytest.mark.tc(41)
def test_the_calculated_age_continues_when_the_published_one_restarts(cleaned: dict[str, dict]) -> None:
    rows = cleaned["performance"]["source age restarts"]
    assert [(row["source_loan_age"], row["loan_age_calc"]) for row in rows] == [(1, 1), (1, 2), (2, 3)]


def test_a_missing_loss_stays_empty(cleaned: dict[str, dict]) -> None:
    march, april = (cleaned["performance"][f"exit in {month} 2026 without a loss"][1] for month in ("March", "April"))
    assert (march["actual_loss"], march["loss_missing_reason"]) == (None, "unexplained")
    assert (april["actual_loss"], april["loss_missing_reason"]) == (None, "near_cutoff")


def test_the_highest_severity_of_a_row_is_kept(cleaned: dict[str, dict]) -> None:
    severity = {case: row["max_severity"] for case, row in cleaned["origination"].items()}
    assert severity["clean"] == "NONE"
    assert severity["DTI not available"] == "INFO"
    assert severity["LTV 81 without insurance"] == "WARN"
    assert severity["LTV 5"] == "ERROR"


def test_every_tag_of_the_configuration_has_a_place() -> None:
    """The order of the file is the order of the tags in error_tags, and no tag is there twice for one table."""
    rules = load_rules()
    assert len({(rule.tag, rule.table) for rule in rules}) == len(rules)
    assert {rule.severity for rule in rules} == {"ERROR", "WARN", "INFO"}
    assert {rule.action for rule in rules} == {"reject", "block", "quarantine", "tag", "count"}


def test_money_is_never_a_floating_point_number(built_types: dict[str, str]) -> None:
    assert [name for name, kind in built_types.items() if kind in ("double", "float")] == []


@pytest.fixture(scope="module")
def built_types(spark: SparkSession) -> dict[str, str]:
    types = {}
    for kind in ("origination", "performance"):
        types |= dict(typed_lines(bronze_rows(spark, kind, [(2007, source_line(kind))]), kind).dtypes)
    assert types["current_upb"] == types["actual_loss"] == "decimal(14,2)"
    return types


def test_rows_that_cannot_be_used_leave_with_a_reason(spark: SparkSession) -> None:
    """Identical copies: one stays. Different copies: none stays. No reason quotes a value."""
    lines = [
        source_line("origination", loan_id=loan_id(1)),
        source_line("origination", loan_id=loan_id(1)),
        source_line("origination", loan_id=loan_id(2)),
        source_line("origination", loan_id=loan_id(2), fico=700),
        source_line("origination"),
        source_line("origination", loan_id=loan_id(3), orig_upb="two hundred"),
        source_line("origination", loan_id=loan_id(4), first_payment_date=200713),
        source_line("origination", loan_id=loan_id(5)).rpartition("|")[0],
    ]
    rows = find_problems(
        typed_lines(bronze_rows(spark, "origination", [(2007, line) for line in lines]), "origination"), "origination"
    )
    found = rows.select("line_no", F.transform("problems", lambda problem: problem.reason).alias("reasons"))
    assert {row["line_no"]: row["reasons"] for row in found.collect()} == {
        1: [],
        2: ["DUPLICATE_LOAN: 2 lines with this key, identical, the first is kept"],
        3: ["DUPLICATE_LOAN: 2 lines with this key, not identical"],
        4: ["DUPLICATE_LOAN: 2 lines with this key, not identical"],
        5: ["MISSING_KEY: loan_id"],
        6: ["INVALID_NUMBER: orig_upb"],
        7: ["INVALID_DATE: first_payment_month"],
        8: ["LAYOUT_MISMATCH: 30 fields instead of 31"],
    }
