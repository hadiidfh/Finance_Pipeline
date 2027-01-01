"""Tests for tools/make_fixture.py.

The generator states its expected results by hand. This file reads the generated files again
with its own small reading of the rules and compares. It uses nothing from the generator
except its command, and nothing from the pipeline.
"""

import csv
import datetime
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from pathlib import Path
from statistics import mean

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools"
VINTAGES = (2007, 2015, 2020)
CREDIT = ("02", "03", "09")

TAG_ORDER = [
    "LAYOUT_MISMATCH",
    "MISSING_KEY",
    "INVALID_NUMBER",
    "INVALID_DATE",
    "DUPLICATE_LOAN",
    "DUPLICATE_LOAN_MONTH",
    "INVALID_LOAN_ID",
    "FICO_MISSING",
    "DTI_MISSING",
    "DTI_NOT_APPLICABLE",
    "LTV_MISSING",
    "CLTV_MISSING",
    "LTV_OUT_OF_RANGE",
    "RATE_INVALID",
    "UPB_NEGATIVE",
    "UPB_ZERO_ACTIVE",
    "STATUS_NOT_LISTED",
    "LOSS_SIGN_UNUSUAL",
    "EXIT_CODE_NOT_LISTED",
    "CATEGORY_MISMATCH",
    "STATE_NO_SERIES",
    "PLAN_BEFORE_2014",
    "NAME_VARIANT",
    "TERM_DATE_MISMATCH",
    "CLTV_BELOW_LTV",
    "UPB_PARTS_MISMATCH",
    "LOSS_WRONG_CODE",
    "LOSS_MISSING_EXPLAINED",
    "LOSS_MISSING_UNEXPLAINED",
    "LOSS_PARTS_MISMATCH",
    "EXIT_DATE_DIFF",
    "STATUS_JUMP",
    "ORPHAN_PERFORMANCE",
    "ROW_AFTER_EXIT",
    "MONTH_GAP",
    "LATE_ENTRY",
    "SOURCE_AGE_RESTARTED",
    "MI_EXPECTED",
]


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def generate(folder, hash_seed="0"):
    command = [sys.executable, str(TOOLS / "make_fixture.py"), "--out", str(folder)]
    environment = os.environ | {"PYTHONHASHSEED": hash_seed}
    subprocess.run(command, check=True, capture_output=True, env=environment)
    return folder


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("fixture"))


@pytest.fixture(scope="module")
def expected(folder):
    return json.loads((folder / "expected.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------
# A second reading of the files
# ---------------------------------------------------------------------------------------

ORIG = [
    "fico",
    "first_payment_date",
    "first_time_homebuyer",
    "maturity_date",
    "msa",
    "mi_pct",
    "units",
    "occupancy",
    "cltv",
    "dti",
    "orig_upb",
    "ltv",
    "orig_rate",
    "channel",
    "prepay_penalty",
    "amortization_type",
    "state",
    "property_type",
    "postal_code",
    "loan_id",
    "loan_purpose",
    "orig_term",
    "num_borrowers",
    "seller_name",
    "super_conforming",
    "pre_harp_loan_id",
    "special_program",
    "harp_indicator",
    "valuation_method",
    "interest_only",
    "vantage_score",
]
PERF = [
    "loan_id",
    "report_month",
    "current_upb",
    "status_code",
    "source_loan_age",
    "remaining_months",
    "defect_settlement_date",
    "modification_flag",
    "exit_code",
    "exit_date",
    "current_rate",
    "non_interest_upb",
    "last_paid_due_date",
    "mi_recoveries",
    "net_sales_proceeds",
    "non_mi_recoveries",
    "total_expenses",
    "legal_costs",
    "maintenance_costs",
    "taxes_insurance",
    "misc_expenses",
    "actual_loss",
    "cum_mod_cost",
    "step_rate_flag",
    "payment_deferral_flag",
    "eltv",
    "removal_upb",
    "accrued_interest",
    "disaster_flag",
    "assistance_plan",
    "current_mod_cost",
    "interest_bearing_upb",
    "mi_cancel_flag",
    "servicer_name",
    "cramdown_cost",
]
DATES = {
    "first_payment_date",
    "maturity_date",
    "report_month",
    "exit_date",
    "defect_settlement_date",
    "last_paid_due_date",
}
NUMBERS = {
    "fico", "mi_pct", "units", "cltv", "dti", "orig_upb", "ltv", "orig_rate", "orig_term",
    "num_borrowers", "current_upb", "source_loan_age", "remaining_months", "current_rate",
    "non_interest_upb", "mi_recoveries", "net_sales_proceeds", "non_mi_recoveries",
    "total_expenses", "legal_costs", "maintenance_costs", "taxes_insurance", "misc_expenses",
    "actual_loss", "eltv", "removal_upb", "accrued_interest", "interest_bearing_upb",
}  # fmt: skip


def months(text):
    """Months since year 0, or None if the text is not a month."""
    if not re.fullmatch(r"\d{4}(0[1-9]|1[0-2])", text):
        return None
    return int(text[:4]) * 12 + int(text[4:]) - 1


def number(text, missing=None):
    return None if text in ("", missing) else Decimal(text)


class Scan:
    """All rows of the six files with the tags and quarantine rules found by this test."""

    def __init__(self, folder):
        self.orig, self.perf = [], []
        for vintage in VINTAGES:
            for kind, columns, rows in (("orig", ORIG, self.orig), ("perf", PERF, self.perf)):
                name = f"sample_{kind}_{vintage}.txt"
                lines = (folder / name).read_text(encoding="ascii").splitlines()
                for line_no, line in enumerate(lines, start=1):
                    row = dict(zip(columns, line.split("|"), strict=True))
                    row |= {"file": name, "line": line_no, "vintage": vintage, "raw": line}
                    row |= {"tags": set(), "rules": []}
                    rows.append(row)

        self.quarantine(self.orig, ("loan_id",), "DUPLICATE_LOAN")
        self.quarantine(self.perf, ("loan_id", "report_month"), "DUPLICATE_LOAN_MONTH")
        self.loans = {row["loan_id"]: row for row in self.orig if not row["rules"]}
        for row in self.perf:
            if row["loan_id"] and row["loan_id"] not in self.loans:
                row["rules"].append(("BUS-02", "ORPHAN_PERFORMANCE"))

        for row in self.loans.values():
            self.tag_origination(row)
        self.history = defaultdict(list)
        for row in self.perf:
            if not row["rules"]:
                row["month"] = months(row["report_month"])
                self.history[row["loan_id"]].append(row)
        for loan_id, rows in self.history.items():
            rows.sort(key=lambda row: row["month"])
            for row in rows:
                self.tag_performance(row)
            self.tag_order(self.loans[loan_id], rows)

    @staticmethod
    def quarantine(rows, key, duplicate):
        groups = defaultdict(list)
        for row in rows:
            if not all(row[column] for column in key):
                row["rules"].append(("SCH-02", "MISSING_KEY"))
                continue
            if any(row.get(c) and months(row[c]) is None for c in DATES):
                row["rules"].append(("SCH-03", "INVALID_DATE"))
            if any(row.get(c) and not re.fullmatch(r"-?\d+(\.\d+)?", row[c]) for c in NUMBERS):
                row["rules"].append(("SCH-03", "INVALID_NUMBER"))
            if not row["rules"]:
                groups[row["vintage"], *(row[column] for column in key)].append(row)
        for group in groups.values():
            identical = len({row["raw"] for row in group}) == 1
            for row in group[1:] if identical else group:
                row["rules"].append(("SCH-04", duplicate))

    @staticmethod
    def tag_origination(row):
        add = row["tags"].add
        fico = number(row["fico"], "9999")
        ltv, cltv = number(row["ltv"], "999"), number(row["cltv"], "999")
        harp = row["harp_indicator"] == "Y"
        row["segment"] = 7
        if fico is not None and ltv is not None:
            row["segment"] = (1 if fico < 680 else 2 if fico < 740 else 3) + (3 if ltv > 80 else 0)
        row["first"] = months(row["first_payment_date"])

        if not re.fullmatch(rf"[FA]{row['vintage'] % 100:02d}Q[1-4]\d{{7}}", row["loan_id"]):
            add("INVALID_LOAN_ID")
        if fico is None:
            add("FICO_MISSING")
        if row["dti"] == "999":
            add("DTI_NOT_APPLICABLE" if harp else "DTI_MISSING")
        if ltv is None:
            add("LTV_MISSING")
        if cltv is None:
            add("CLTV_MISSING")
        # In this fixture only the 2020 vintage starts in 2018Q2 or later.
        wide = harp or row["vintage"] == 2020
        for value, low, high in ((ltv, 6, 105), (cltv, 6, 200)):
            if value is not None and not (1 if wide else low) <= value <= (998 if wide else high):
                add("LTV_OUT_OF_RANGE")
        if not 0 < number(row["orig_rate"]) <= 12:
            add("RATE_INVALID")
        lists = {
            "first_time_homebuyer": "YN9",
            "occupancy": "PIS9",
            "channel": "RBCT9",
            "loan_purpose": "PCNR9",
            "units": ("1", "2", "3", "4", "99"),
            "property_type": ("SF", "PU", "CO", "CP", "MH", "99"),
        }
        if any(row[column] not in allowed for column, allowed in lists.items()):
            add("CATEGORY_MISMATCH")
        if row["state"] in ("GU", "PR", "VI"):
            add("STATE_NO_SERIES")
        if row["seller_name"] == "EXAMPLE BANK NA":
            add("NAME_VARIANT")
        if months(row["maturity_date"]) - row["first"] + 1 != int(row["orig_term"]):
            add("TERM_DATE_MISMATCH")
        if ltv is not None and cltv is not None and cltv < ltv:
            add("CLTV_BELOW_LTV")
        if ltv is not None and ltv > 80 and row["mi_pct"] == "0" and not harp:
            add("MI_EXPECTED")

    @staticmethod
    def tag_performance(row):
        add = row["tags"].add
        value = {column: number(row[column]) for column in NUMBERS if column in row}
        code = row["exit_code"]
        status = row["status_code"]
        row["late"] = int(status) if re.fullmatch(r"\d\d", status) else None
        row["exit_month"] = months(row["exit_date"] or row["report_month"]) if code else None

        if not 0 < value["current_rate"] <= 12:
            add("RATE_INVALID")
        if value["current_upb"] < 0:
            add("UPB_NEGATIVE")
        if value["current_upb"] == 0 and not code:
            add("UPB_ZERO_ACTIVE")
        if row["late"] is None and status not in ("RA", "XX"):
            add("STATUS_NOT_LISTED")
        if code not in ("", "01", "02", "03", "09", "15", "16", "96"):
            add("EXIT_CODE_NOT_LISTED")
        if (
            row["modification_flag"] not in ("Y", "P", "")
            or row["assistance_plan"] not in ("F", "R", "T", "")
            or row["payment_deferral_flag"] not in ("C", "P", "")
            or row["mi_cancel_flag"] not in ("Y", "N", "7")
        ):
            add("CATEGORY_MISMATCH")
        if row["assistance_plan"] and row["month"] < months("201401"):
            add("PLAN_BEFORE_2014")
        tolerance = 1000 if value["source_loan_age"] <= 6 else Decimal("0.01")
        parts = value["interest_bearing_upb"] + value["non_interest_upb"]
        if abs(value["current_upb"] - parts) > tolerance:
            add("UPB_PARTS_MISMATCH")

        if value["actual_loss"] is None:
            if code in (*CREDIT, "15"):
                explained = row["defect_settlement_date"] or row["exit_month"] >= months("202604")
                add("LOSS_MISSING_EXPLAINED" if explained else "LOSS_MISSING_UNEXPLAINED")
        else:
            if code not in (*CREDIT, "15"):
                add("LOSS_WRONG_CODE")
            recoveries = (value[c] for c in ("net_sales_proceeds", "non_mi_recoveries", "mi_recoveries"))
            if any(amount > 0 for amount in recoveries) or value["total_expenses"] < 0:
                add("LOSS_SIGN_UNUSUAL")
            total = sum(
                value[c]
                for c in (
                    "removal_upb",
                    "net_sales_proceeds",
                    "accrued_interest",
                    "total_expenses",
                    "mi_recoveries",
                    "non_mi_recoveries",
                )
            )
            expenses = sum(value[c] for c in ("legal_costs", "maintenance_costs", "taxes_insurance", "misc_expenses"))
            cent = Decimal("0.01")
            if abs(total - value["actual_loss"]) > cent or abs(expenses - value["total_expenses"]) > cent:
                add("LOSS_PARTS_MISMATCH")
        if code and abs(row["exit_month"] - row["month"]) > 1:
            add("EXIT_DATE_DIFF")

    @staticmethod
    def tag_order(loan, rows):
        if rows[0]["month"] - loan["first"] > 12:
            rows[0]["tags"].add("LATE_ENTRY")
        for before, row in pairwise(rows):
            step = row["month"] - before["month"]
            if step > 1:
                row["tags"].add("MONTH_GAP")
            if step == 1 and None not in (row["late"], before["late"]) and row["late"] > before["late"] + 1:
                row["tags"].add("STATUS_JUMP")
        ended = False
        restarted = False
        for row in rows:
            row["age"] = row["month"] - loan["first"] + 1
            if ended:
                row["tags"].add("ROW_AFTER_EXIT")
            ended = ended or bool(row["exit_code"])
            if not restarted and row["modification_flag"] in ("Y", "P") and int(row["source_loan_age"]) < row["age"]:
                row["tags"].add("SOURCE_AGE_RESTARTED")
                restarted = True

    def default_of(self, loan_id):
        for row in self.history[loan_id]:
            if (row["late"] or 0) >= 3 or row["exit_code"] in CREDIT:
                return row
        return None

    def exit_of(self, loan_id):
        return next((row for row in self.history[loan_id] if row["exit_code"]), None)

    def active(self, month):
        """Rows without an exit code in one month, with their loan."""
        return [
            (self.loans[row["loan_id"]], row)
            for row in self.perf
            if not row["rules"] and row["report_month"] == month and not row["exit_code"]
        ]


@pytest.fixture(scope="module")
def scan(folder):
    return Scan(folder)


# ---------------------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------------------


def checksums(folder):
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_two_runs_are_byte_identical(folder, tmp_path):
    first = checksums(folder)
    assert len(first) == 12
    assert checksums(generate(tmp_path / "second", hash_seed="4711")) == first


def test_files_use_lf_and_match_the_stated_line_counts(folder, expected):
    total = 0
    for name, facts in expected["files"].items():
        content = (folder / name).read_bytes()
        assert b"\r" not in content
        assert content.count(b"\n") == facts["lines"]
        total += facts["lines"] if facts["kind"] == "performance" else 0
    assert len(expected["files"]) == 6
    assert total <= 16_000


def test_every_loan_id_is_made_up(folder):
    texts = [p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()]
    texts += [p.read_text(encoding="utf-8") for p in TOOLS.glob("*.py")]
    found = [int(n) for text in texts for n in re.findall(r"[A-Z]\d{2}Q\d(\d{7})", text)]
    assert len(found) > 1000
    assert min(found) >= 9_900_000


def test_bad_file_has_one_short_line(folder, expected):
    good = (folder / "sample_perf_2007.txt").read_text().splitlines()
    bad = (folder / "bad/sample_perf_2007.txt").read_text().splitlines()
    different = [n for n, (a, b) in enumerate(zip(good, bad, strict=True), start=1) if a != b]
    planted = expected["rejected_files"][0]
    assert different == [planted["line_no"]]
    assert planted["tag"] == "LAYOUT_MISMATCH"
    assert Counter(line.count("|") + 1 for line in bad) == {35: len(good) - 1, 34: 1}


def test_changed_file_differs_in_one_amount(folder, expected):
    good = (folder / "sample_orig_2007.txt").read_text().splitlines()
    changed = (folder / "changed/sample_orig_2007.txt").read_text().splitlines()
    pairs = [(n, a, b) for n, (a, b) in enumerate(zip(good, changed, strict=True), 1) if a != b]
    assert [n for n, _, _ in pairs] == [expected["rejected_files"][1]["line_no"]]
    fields = zip(ORIG, pairs[0][1].split("|"), pairs[0][2].split("|"), strict=True)
    assert [name for name, a, b in fields if a != b] == ["orig_upb"]


def test_2015_performance_is_shuffled(scan):
    ids = [row["loan_id"] for row in scan.perf if row["vintage"] == 2015]
    assert sum(a != b for a, b in pairwise(ids)) > len(ids) * 0.9


def test_mortgage_rate_file(folder):
    with (folder / "weekly,_ending_thursday.csv").open(newline="") as file:
        header, *rows = csv.reader(file)
    assert header == ["observation_date", "MORTGAGE30US"]
    days = [datetime.date.fromisoformat(day) for day, _ in rows]
    assert (len(days), days[0], days[-1]) == (1017, datetime.date(2007, 1, 4), datetime.date(2026, 6, 25))
    assert {(b - a).days for a, b in pairwise(days)} == {7}
    assert all(re.fullmatch(r"\d\.\d\d", rate) for _, rate in rows)
    rates = [Decimal(rate) for _, rate in rows]
    assert Decimal("2.65") <= min(rates) and max(rates) <= Decimal("7.79")
    march = [Decimal(rate) for day, rate in rows if day.startswith("2021-03")]
    assert mean(march) == Decimal("3.0825")


def test_unemployment_files(folder):
    parts = sorted((folder / "bls/retrieved_at=20261231T000000Z").iterdir())
    responses = [json.loads(part.read_text()) for part in parts]
    assert {response["status"] for response in responses} == {"REQUEST_SUCCEEDED"}
    series = [response["Results"]["series"] for response in responses]
    assert [len(part) for part in series] == [50, 1]
    everything = [item for part in series for item in part]
    assert len({item["seriesID"] for item in everything}) == 51
    for item in everything:
        assert re.fullmatch(r"LASST\d{2}0000000000003", item["seriesID"])
        found = [(entry["year"], entry["period"]) for entry in item["data"]]
        assert found == sorted(found, reverse=True)
        assert (len(set(found)), found[0], found[-1]) == (234, ("2026", "M06"), ("2007", "M01"))
        gaps = [entry for entry in item["data"] if entry["value"] == "-"]
        assert [(gap["year"], gap["period"]) for gap in gaps] == [("2025", "M10")]
        assert gaps[0]["footnotes"][0]["text"]


# ---------------------------------------------------------------------------------------
# Tags, quarantine and planted cases
# ---------------------------------------------------------------------------------------


def test_every_row_has_exactly_the_stated_tags(scan, expected):
    stated = {(row["source_file"], row["line_no"]): row for row in expected["rows"]}
    assert len(stated) == len(expected["rows"])
    for row in scan.orig + scan.perf:
        entry = stated.pop((row["file"], row["line"]), {"error_tags": [], "quarantine": []})
        where = (row["file"], row["line"], entry.get("case"))
        rules = [(rule["rule_id"], rule["tag"]) for rule in entry["quarantine"]]
        assert (where, rules) == (where, row["rules"])
        tags = None if row["rules"] else sorted(row["tags"], key=TAG_ORDER.index)
        assert (where, entry["error_tags"]) == (where, tags)
    assert not stated


def test_every_tag_is_planted(expected):
    tags = {tag for row in expected["rows"] for tag in row["error_tags"] or []}
    tags |= {rule["tag"] for row in expected["rows"] for rule in row["quarantine"]}
    tags |= {rejected["tag"] for rejected in expected["rejected_files"]} - {None}
    assert tags == set(TAG_ORDER)


def test_ops_counts(scan, expected):
    counts = {name: dict.fromkeys(map(str, VINTAGES), 0) for name in expected["ops_counts"]}
    for loan_id, loan in scan.loans.items():
        vintage = str(loan["vintage"])
        counts["SEGMENT_UNKNOWN"][vintage] += loan["segment"] == 7
        default = scan.default_of(loan_id)
        for row in scan.history[loan_id]:
            before = default is None or row["month"] < default["month"]
            counts["RA_BEFORE_90"][vintage] += row["status_code"] == "RA" and before
            counts["CREDIT_EXIT_NOT_90"][vintage] += row["exit_code"] in CREDIT and row["late"] in (0, 1, 2)
    assert counts == expected["ops_counts"]


def test_every_placeholder_code_is_in_the_files(scan):
    codes = {
        "fico": "9999",
        "mi_pct": "999",
        "cltv": "999",
        "dti": "999",
        "ltv": "999",
        "units": "99",
        "property_type": "99",
        "num_borrowers": "99",
        "first_time_homebuyer": "9",
        "occupancy": "9",
        "channel": "9",
        "loan_purpose": "9",
        "postal_code": "000",
    }
    for column, code in codes.items():
        assert any(row[column] == code for row in scan.loans.values()), column
    assert any(row["eltv"] == "999" and row["report_month"] >= "201704" for row in scan.perf)


@pytest.mark.parametrize("case", [
    # Section 14.1 of the build specification, in its order.
    "origination row twice, identical", "loan-month twice, identical",
    "loan-month twice, different", "origination row without a loan ID",
    "performance row without origination", "month 13 in a reporting month",
    "text in a monthly balance", "monthly rate 0", "monthly rate 50", "balance 0 while active",
    "status jumps from 01 to 03", "status 01 to 03 across a missing month",
    "row after an exit row", "first record 13 months after the first payment",
    "loss with exit code 01", "loss parts differ by 0.02",
    "loss missing, explained by a defect settlement", "credit exit without a loss value and",
    "default in 2010 with a gain of 3,000", "sold in December 2018",
    "default in 2020, loss recorded in 2022", "negative remaining months",
    "HARP loan without DTI", "source loan age restarts", "too young for age 60",
    "four tags in one row", "plan F in January and February 2024",
])  # fmt: skip
def test_planted_case_is_listed(expected, case):
    names = {row["case"] for row in expected["rows"]}
    names |= {example["what"] for example in expected["examples"]}
    if "identical" in case:  # listed under the copy that goes to quarantine
        case = {
            "origination row twice, identical": "second copy of an origination row",
            "loan-month twice, identical": "second copy of a performance row",
        }[case]
    assert any(case in name for name in names)


# ---------------------------------------------------------------------------------------
# Exact sizes
# ---------------------------------------------------------------------------------------


def test_loans_per_vintage(scan, expected):
    for vintage in VINTAGES:
        ids = {row["loan_id"] for row in scan.orig if row["vintage"] == vintage} - {""}
        clean = [row for row in scan.loans.values() if row["vintage"] == vintage]
        assert expected["vintages"][str(vintage)] == {"distinct_loans": len(ids), "clean_loans": len(clean)}
        assert all(scan.history[row["loan_id"]] for row in clean)


def test_segments_of_2020(scan):
    loans = [row for row in scan.loans.values() if row["vintage"] == 2020]
    sizes = Counter(row["segment"] for row in loans)
    assert [sizes[key] for key in (1, 2, 3, 4, 7)] == [9, 10, 99, 100, 3]
    assert sizes[5] >= 12 and sizes[6] >= 12
    defaults = [scan.default_of(row["loan_id"]) for row in loans if row["segment"] in (1, 7)]
    by_age_60 = [row for row in defaults if row and row["age"] <= 60]
    assert 0 < len(by_age_60) < 12


def test_states_of_march_2021(scan):
    rows = [(loan, row) for loan, row in scan.active("202103") if row["late"] is not None]
    sizes = Counter(loan["state"] for loan, _ in rows)
    assert {state: sizes.pop(state) for state in ("WY", "VT", "OH", "TX", "PR")} == {
        "WY": 9,
        "VT": 10,
        "OH": 99,
        "TX": 100,
        "PR": 4,
    }
    assert {loan["state"] for loan in scan.loans.values()} == {"WY", "VT", "OH", "TX", "PR", *sizes}
    assert min(sizes.values()) >= 20
    small = [row["late"] for loan, row in rows if loan["state"] in ("WY", "PR")]
    assert len(small) == 13 and max(small) >= 3 and min(small) == 0


def test_june_2016_is_the_brl_14_example(scan):
    rows = [row for loan, row in scan.active("201606") if loan["vintage"] == 2015]
    statuses = Counter(row["status_code"] for row in rows)
    assert (len(rows), statuses["XX"], statuses["RA"]) == (200, 4, 1)
    assert sum((row["late"] or 0) >= 1 for row in rows) == 14


def test_ages(scan):
    for vintage in VINTAGES:
        loans = [row for row in scan.loans.values() if row["vintage"] == vintage]
        assert max(row["age"] for loan in loans for row in scan.history[loan["loan_id"]]) >= 60
        oldest_possible = [months("202606") - loan["first"] + 1 for loan in loans]
        assert sum(age < 60 for age in oldest_possible) == (1 if vintage == 2020 else 0)


# ---------------------------------------------------------------------------------------
# Worked examples: calculate every Gold example again from the files
# ---------------------------------------------------------------------------------------


def text(amount, places):
    return str(Decimal(amount).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def as_date(month):
    return f"{month // 12:04d}-{month % 12 + 1:02d}-01"


def measure(numerator, denominator, loans):
    return {
        "numerator": text(numerator, "0.01"),
        "denominator": text(denominator, "0.01"),
        "loans_behind": loans,
        "value": text(Decimal(numerator) / Decimal(denominator), "0.000001"),
        "low_observations": loans < 100,
    }


def fact_default(scan, loan_id):
    row = scan.default_of(loan_id)
    if row is None:
        return None
    exit_row, last = scan.exit_of(loan_id), scan.history[loan_id][-1]
    loss = exit_row and exit_row["actual_loss"]
    if exit_row and exit_row["exit_code"] in CREDIT:
        outcome = "ended with a qualifying loss" if loss else "ended, loss not available"
    elif exit_row:
        sold = exit_row["exit_code"] == "15"
        outcome = "sold (code 15)" if sold else "ended with another code"
    elif last["late"] is None:
        outcome = f"unresolved: {last['status_code']}"
    else:
        outcome = "unresolved: still delinquent" if last["late"] else "recovered and still active"
    return {
        "default_month": as_date(row["month"]),
        "default_year": row["month"] // 12,
        "default_loan_age": row["age"],
        "forbearance_group": (
            "not available"
            if row["month"] < months("201401")
            else "during forbearance"
            if row["assistance_plan"] == "F"
            else "outside forbearance"
        ),
        "outcome": outcome,
        "led_to_loss": bool(loss) and exit_row["exit_code"] in CREDIT and Decimal(loss) > 0,
    }


def main_loss(scan, loan_id, codes=CREDIT):
    row = scan.exit_of(loan_id)
    if row and row["exit_code"] in codes and row["actual_loss"]:
        return Decimal(row["actual_loss"]), Decimal(row["removal_upb"])
    return None


def hidden_segments(scan, vintage):
    """The groups below 10 loans, and one more if everybody could work out the small ones (BRL-18).

    The defaults of the small groups together are All minus the shown groups. Every public credit exit is one of them.
    If these exits already make up the whole sum, nothing is left for the other small groups, and every value is known.
    """
    groups = defaultdict(list)
    for key, loan in scan.loans.items():
        if loan["vintage"] == vintage:
            groups[loan["segment"]].append(key)
    small = {segment for segment, keys in groups.items() if len(keys) < 10}
    inside = [key for segment in small for key in groups[segment]]
    exits = [row for key in inside if (row := scan.exit_of(key)) and row["exit_code"] in CREDIT]
    if len(exits) == sum(scan.default_of(key) is not None for key in inside):
        small.add(min(groups.keys() - small, key=lambda segment: len(groups[segment])))
    return small


def calculate(scan, table, where):
    """Return what the files say about one example, or None if this test cannot know it."""
    loan_id = where.get("loan_id")
    loans = [
        (key, loan)
        for key, loan in scan.loans.items()
        if where.get("vintage") in (None, loan["vintage"]) and where.get("segment_key", 0) in (0, loan["segment"])
    ]
    name = where.get("measure")
    if table == "gold.fact_default":
        return fact_default(scan, loan_id)
    if table == "gold.fact_loss":
        row = scan.exit_of(loan_id)
        return {
            "loss_type": "code 15" if row["exit_code"] == "15" else "main",
            "exit_code": row["exit_code"],
            "actual_loss": row["actual_loss"],
            "removal_upb": row["removal_upb"],
            "loss_month": as_date(row["exit_month"]),
        }
    if table == "gold.fact_exit":
        row = scan.exit_of(loan_id)
        return {"exit_code": row["exit_code"] if row else "not ended"}
    if table == "gold.dim_loan":
        return {"segment_key": scan.loans[loan_id]["segment"]}
    if table in ("gold.agg_delinquency_month", "gold.agg_state_month", "gold.pub_state_month"):
        month = where["month_key"][:7].replace("-", "")
        rows = [
            row
            for loan, row in scan.active(month)
            if where.get("vintage") in (None, loan["vintage"]) and where.get("state_key") in (None, loan["state"])
        ]
        numbers = [row for row in rows if row["late"] is not None]
        if name in ("rate_30_plus_loans", "rate_90_plus_loans"):
            limit = 1 if "30" in name else 3
            count = sum(row["late"] >= limit for row in numbers)
            return measure(count, len(numbers), len(numbers)) | {"is_hidden": len(numbers) < 10}
        if name in ("active_loans", "loans_xx", "loans_ra"):
            wanted = {"loans_xx": ["XX"], "loans_ra": ["RA"]}.get(name)
            count = sum(wanted is None or row["status_code"] in wanted for row in rows)
            return measure(count, 1, count)
        assert rows  # an economic value needs loans in that state and month
        return None
    if table == "gold.pub_default_curve":
        return {"is_hidden": where["segment_key"] in hidden_segments(scan, where["vintage"])}
    if table == "gold.agg_default_curve":
        ages = [(scan.default_of(key) or {"age": 999})["age"] for key, _ in loans]
        young = sum(months("202606") - loan["first"] + 1 < where["loan_age"] for _, loan in loans)
        entries = sum("LATE_ENTRY" in scan.history[key][0]["tags"] for key, _ in loans)
        return measure(sum(age <= where["loan_age"] for age in ages), len(loans), len(loans)) | {
            "age_complete": young == 0,
            "loans_below_age": young,
            "late_entry_loans": entries,
        }
    if table == "gold.agg_loss_segment":
        codes = CREDIT if where["loss_type"] == "main" else ("15",)
        losses = [loss for key, _ in loans if (loss := main_loss(scan, key, codes))]
        total, removal = (sum(column) for column in zip(*losses, strict=True))
        exits = [scan.exit_of(key) for key, _ in loans]
        empty = sum(bool(row) and row["exit_code"] in codes and not row["actual_loss"] for row in exits)
        return {
            "total_loss": lambda: measure(total, 1, len(losses)),
            "average_loss": lambda: measure(total, len(losses), len(losses)),
            "severity": lambda: measure(total, removal, len(losses)),
            "loans_with_loss": lambda: measure(len(losses), 1, len(losses)),
            "credit_exits_without_loss": lambda: measure(empty, 1, empty),
        }[name]()
    if table == "gold.agg_exit":
        exits = [scan.exit_of(key) for key, _ in loans]
        codes = [row["exit_code"] if row else "not ended" for row in exits]
        return measure(codes.count(where["exit_code"]), 1, 1)
    if table == "gold.agg_default_outcome":
        found = [fact_default(scan, key) for key, _ in loans]
        count = sum(
            bool(f) and (f["default_year"], f["outcome"]) == (where["default_year"], where["outcome"]) for f in found
        )
        return measure(count, 1, 1)
    if table == "gold.agg_forbearance_year":
        if name.startswith("loans_in_forbearance"):
            low, high = where["year"] * 12, where["year"] * 12 + 11
            if name.endswith("covid_period"):
                low, high = max(low, months("202003")), min(high, months("202310"))
            count = sum(
                any(row["assistance_plan"] == "F" and low <= row["month"] <= high for row in scan.history[key])
                for key, _ in loans
            )
            return measure(count, 1, 1)
        found = [
            (key, f)
            for key, _ in loans
            if (f := fact_default(scan, key))
            and (f["default_year"], f["forbearance_group"]) == (where["year"], where["forbearance_group"])
        ]
        losses = [loss[0] for key, _ in found if (loss := main_loss(scan, key))]
        total = {
            "defaults": len(found),
            "net_loss": sum(losses),
            "defaults_led_to_loss": sum(loss > 0 for loss in losses),
        }[name]
        return measure(total, 1, 1)
    if table == "gold.dim_month":
        return {"in_covid_policy_period": "2020-03-01" <= where["month_key"] <= "2023-10-01"}
    assert table in ("gold.fact_state_economy_month", "silver.loan_origination", "silver.loan_performance")
    return None


def test_gold_examples_follow_from_the_files(scan, expected):
    checked = Counter()
    for example in expected["examples"]:
        result = calculate(scan, example["table"], example["where"])
        if result is None:
            continue
        found = {key: result[key] for key in example["expect"]}
        label = (example["what"], example["table"], example["where"])
        assert (label, found) == (label, example["expect"])
        checked[example["table"]] += 1
    assert len(checked) == 14  # every Gold table that has an example, without the economic one


def test_every_default_and_loss_is_an_example(scan, expected):
    listed = defaultdict(set)
    for example in expected["examples"]:
        listed[example["table"]].add(example["where"].get("loan_id"))
    defaulted = {key for key in scan.loans if scan.default_of(key)}
    assert listed["gold.fact_default"] == defaulted
    assert listed["gold.fact_loss"] == {key for key in scan.loans if main_loss(scan, key, (*CREDIT, "15"))}
    outcomes = {fact_default(scan, key)["outcome"] for key in defaulted}
    assert len(outcomes) == 8


def test_every_worked_example_rule_is_listed(expected):
    rules = " ".join(example["rule"] + " " + example["what"] for example in expected["examples"])
    for rule in (
        "BRL-01",
        "BRL-04",
        "BRL-08",
        "BRL-10",
        "BRL-11",
        "BRL-12",
        "BRL-13",
        "BRL-14",
        "BRL-16",
        "BRL-17",
        "BRL-18",
        "TR-04",
    ):
        assert rule in rules
    assert "BRL-05, 10, 15" in rules
    assert "BRL-01, 03, 16" in rules


def test_silver_examples_point_to_existing_clean_rows(scan, expected):
    clean = {(row["loan_id"], as_date(row["month"])): row for rows in scan.history.values() for row in rows}
    severities = []
    for example in expected["examples"]:
        where = example["where"]
        if example["table"] == "silver.loan_performance":
            row = clean[where["loan_id"], where["report_month"]]
            ages = {
                "loan_age_calc": row["age"],
                "source_loan_age": int(row["source_loan_age"]),
                "remaining_months": int(row["remaining_months"]),
            }
            for column in ages.keys() & example["expect"].keys():
                assert example["expect"][column] == ages[column]
        elif example["table"] == "silver.loan_origination":
            row = scan.loans[where["loan_id"]]
        else:
            continue
        if "max_severity" in example["expect"]:
            severities.append(row["tags"])
    assert len(severities) >= 10
    assert not any(severities)


# ---------------------------------------------------------------------------------------
# The other independent tools agree
# ---------------------------------------------------------------------------------------


def test_control_totals_explain_every_planted_case(folder, scan):
    control_totals = load_tool("control_totals")
    for vintage in VINTAGES:
        with (folder / f"sample_perf_{vintage}.txt").open("rb") as lines:
            totals = control_totals.count_performance(lines)
        tags = Counter(tag for row in scan.perf if row["vintage"] == vintage for tag in row["tags"])
        # The tool reads the raw file. It still sees the rows that the pipeline quarantines, so
        # it does not count the gaps that quarantine leaves: one in 2007 and one in 2015.
        gaps_from_quarantine = {2007: 1, 2015: 1, 2020: 0}[vintage]
        assert totals["status_jump"] == tags["STATUS_JUMP"]
        assert totals["month_gap"] == tags["MONTH_GAP"] - gaps_from_quarantine
        assert totals["upb_zero_active"] == tags["UPB_ZERO_ACTIVE"]
        assert totals["rate_invalid"] == tags["RATE_INVALID"]
        assert totals["duplicate_loan_month_rows"] == (2 if vintage == 2007 else 0)
        planted = (totals["status_jump"], totals["month_gap"], totals["upb_zero_active"], totals["rate_invalid"])
        assert planted == {2007: (1, 1, 1, 2), 2015: (1, 1, 0, 0), 2020: (0, 0, 0, 0)}[vintage]


def test_recalculate_returns_the_brl_14_value(folder, tmp_path):
    out = tmp_path / "result.json"
    arguments = ["--perf", str(folder / "sample_perf_2015.txt"), "--vintage", "2015"]
    arguments += ["--month", "201606", "--out", str(out)]
    assert load_tool("recalculate").main(arguments) == 0
    measures = json.loads(out.read_text())["measures"]
    assert measures["rate_30_plus_loans"]["value"] == "0.071795"
    assert measures["active_loans"]["numerator"] == "200.00"
