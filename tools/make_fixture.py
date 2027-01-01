"""Make the made-up loan data for the tests, together with the expected results.

    python tools/make_fixture.py --out DIR [--seed 48]

Everything here is invented. Loan IDs use sequence numbers from 9900000 upward, so they
can never be the ID of a real loan.

The expected results are written by hand next to each planted case. They follow the
documents, not the pipeline. This program must never import or copy pipeline code,
because a shared mistake would stay hidden.

How to read this file: first the builders, then the planted cases per vintage, then the
filler loans, then the economic files, then expected.json. Search for the text of a case to
find where it is planted.

The same seed gives the same bytes on every machine. For that reason all chance comes from
Random.random(), the only method whose results Python promises to keep between versions.
"""

import argparse
import datetime
import json
import random
import sys
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ORIG_COLUMNS = [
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
PERF_COLUMNS = [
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

FIRST_SEQUENCE = 9_900_001
CUT_OFF = "2026-06"

# Rules that move a record to quarantine, with the tag that names the problem.
MISSING_KEY = ("SCH-02", "MISSING_KEY")
INVALID_NUMBER = ("SCH-03", "INVALID_NUMBER")
INVALID_DATE = ("SCH-03", "INVALID_DATE")
DUPLICATE_LOAN = ("SCH-04", "DUPLICATE_LOAN")
DUPLICATE_LOAN_MONTH = ("SCH-04", "DUPLICATE_LOAN_MONTH")
ORPHAN = ("BUS-02", "ORPHAN_PERFORMANCE")

# Forbearance groups (BRL-11) and outcomes (BRL-16).
DURING, OUTSIDE, NOT_AVAILABLE = "during forbearance", "outside forbearance", "not available"
WITH_LOSS = "ended with a qualifying loss"
NO_LOSS_VALUE = "ended, loss not available"
SOLD = "sold (code 15)"
OTHER_CODE = "ended with another code"
RECOVERED = "recovered and still active"
STILL_LATE, STILL_RA, STILL_XX = (
    "unresolved: still delinquent",
    "unresolved: RA",
    "unresolved: XX",
)

# FICO and LTV ranges of the segments in BRL-08. Segment 7 is Unknown: no FICO.
SEGMENTS = {
    1: ((600, 679), (60, 80)),
    2: ((680, 739), (60, 80)),
    3: ((740, 820), (60, 80)),
    4: ((600, 679), (81, 97)),
    5: ((680, 739), (81, 97)),
    6: ((740, 820), (81, 97)),
    7: ((9999, 9999), (60, 80)),
}
# Made-up area code and first three digits of the postal code for the states in use.
STATES = {
    "CA": ("90001", "900"),
    "OH": ("90002", "440"),
    "PR": ("90003", "009"),
    "TX": ("90004", "750"),
    "VT": ("90005", "050"),
    "WY": ("90006", "820"),
}


# ---------------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------------


def month_number(text):
    """'2016-06' -> months since year 0, so that months can be added and compared."""
    return int(text[:4]) * 12 + int(text[5:7]) - 1


def yyyymm(number):
    return f"{number // 12:04d}{number % 12 + 1:02d}"


def iso_date(number):
    return f"{number // 12:04d}-{number % 12 + 1:02d}-01"


def money(amount):
    return str(Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def ratio(numerator, denominator):
    value = Decimal(numerator) / Decimal(denominator)
    return str(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def ok(months):
    """A loan that pays on time for this many months."""
    return ["00"] * months


def late(first, last):
    """A loan that falls one more month behind every month."""
    return [f"{status:02d}" for status in range(first, last + 1)]


GAP = [None]  # a month without a record


class Chance:
    """Repeatable choices, built on random() only."""

    def __init__(self, seed):
        self._random = random.Random(seed).random

    def between(self, low, high):
        return low + int(self._random() * (high - low + 1))

    def pick(self, items):
        return items[self.between(0, len(items) - 1)]

    def shuffle(self, items):
        order = sorted((self._random(), position) for position in range(len(items)))
        return [items[position] for _, position in order]


# ---------------------------------------------------------------------------------------
# Builders: a row, a loan, a monthly history, a loss
# ---------------------------------------------------------------------------------------


class Row:
    """One line of a file with its expected result."""

    def __init__(self, fields):
        self.fields = fields
        self.case = None
        self.tags = []
        self.quarantine = []

    def set(self, **changes):
        unknown = changes.keys() - self.fields.keys()
        if unknown:
            raise KeyError(f"unknown columns: {sorted(unknown)}")
        self.fields.update(changes)
        return self

    def expect(self, case, *tags):
        """The row reaches Silver with these tags, in the order of the rule IDs."""
        self.case, self.tags = case, list(tags)
        return self

    def reject(self, case, *rules):
        """The row goes to quarantine under these rules."""
        self.case, self.quarantine = case, list(rules)
        return self

    def copy(self):
        return Row(dict(self.fields))

    def line(self):
        return "|".join(self.fields.values())


class Loan:
    def __init__(self, name, loan_id, vintage, first, orig, rows, segment, state):
        self.name = name
        self.loan_id = loan_id
        self.vintage = vintage
        self.first = first
        self.orig = orig
        self.rows = rows
        self.segment = segment
        self.state = state
        self.clean = True
        self.default = None
        self.loss = None

    def at(self, month):
        """The record of one month, for example loan.at('2008-03')."""
        wanted = yyyymm(month_number(month))
        return next(row for row in self.rows if row.fields["report_month"] == wanted)

    def defaults(self, month, age, group, outcome):
        """State the expected default event (BRL-01, BRL-11, BRL-16). Typed by hand."""
        self.default = {"month": month, "age": age, "group": group, "outcome": outcome}
        return self

    def reject(self, case, *rules):
        """The origination row goes to quarantine, so the performance rows have no parent."""
        self.clean = False
        self.orig.reject(case, *rules)
        for row in self.rows:
            row.reject(f"{case}: its performance row", ORPHAN)
        return self


def paid_off():
    return {"exit_code": "01"}


def left(code):
    return {"exit_code": code}


def loss(
    code, actual, upb, *, proceeds=None, expenses=(2000, 1500, 1000, 500), non_mi=-500, parts_off="0", expenses_off="0"
):
    """Fields of an exit with an Actual Loss whose parts add up.

    Normally the sales proceeds close the sum. If the proceeds are given, the recoveries
    close it. The two `off` amounts plant a sum that does not add up.
    """
    accrued, total = 3000, sum(expenses)
    rest = Decimal(actual) - Decimal(upb) - accrued - total + Decimal(parts_off)
    if proceeds is None:
        proceeds = rest - non_mi
    else:
        non_mi = rest - proceeds
    legal, maintenance, taxes, other = expenses
    return {
        "exit_code": code,
        "removal_upb": money(upb),
        "actual_loss": money(actual),
        "accrued_interest": money(accrued),
        "net_sales_proceeds": money(proceeds),
        "mi_recoveries": money(0),
        "non_mi_recoveries": money(non_mi),
        "total_expenses": money(total),
        "legal_costs": money(legal + Decimal(expenses_off)),
        "maintenance_costs": money(maintenance),
        "taxes_insurance": money(taxes),
        "misc_expenses": money(other),
    }


def history(orig, first, path, start, end, after, principal):
    """Monthly records. `path` has one status per month; None leaves the month out.

    If `end` is given, the last month of `path` is the exit row and gets these fields.
    `after` holds the statuses of records that follow the exit.
    """
    maturity = month_number(orig["maturity_date"][:4] + "-" + orig["maturity_date"][4:])
    balance = Decimal(orig["orig_upb"])
    last_paid = first + start - 1
    exit_at = len(path) - 1 if end else None
    rows = []
    for position, status in enumerate(path + after):
        if status is None:
            continue
        month = first + start + position
        age = start + position + 1
        if status == "00":
            balance -= principal
        if status.isdigit():
            last_paid = month - int(status)
        # The publisher rounds the balance to $1,000 up to source age 6.
        shown = balance
        if age <= 6:
            shown = (balance / 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP) * 1000
        row = Row(dict.fromkeys(PERF_COLUMNS, ""))
        row.set(
            loan_id=orig["loan_id"],
            report_month=yyyymm(month),
            current_upb=money(shown),
            status_code=status,
            source_loan_age=str(age),
            remaining_months=str(maturity - month),
            current_rate=orig["orig_rate"],
            non_interest_upb=money(0),
            last_paid_due_date=yyyymm(last_paid),
            eltv="999" if month < month_number("2017-04") else "55",
            interest_bearing_upb=money(shown),
            mi_cancel_flag="7" if orig["mi_pct"] == "0" else "N",
            servicer_name="EXAMPLE SERVICING",
        )
        if position == exit_at:
            row.set(
                current_upb=money(0),
                interest_bearing_upb=money(0),
                exit_date=yyyymm(month),
                removal_upb=money(shown),
            )
            row.set(**end)
        rows.append(row)
    return rows


class Fixture:
    def __init__(self, seed):
        self.chance = Chance(seed)
        self.sequence = FIRST_SEQUENCE
        self.loans = []
        self.extra_orig = []  # (vintage, row): lines at the end of an origination file
        self.extra_perf = []  # (vintage, row): lines at the end of a performance file
        self.examples = []

    def next_id(self, prefix):
        loan_id = f"{prefix}{self.sequence}"
        self.sequence += 1
        return loan_id

    def loan(
        self,
        name,
        first,
        path,
        *,
        vintage,
        seg=3,
        fico=None,
        ltv=None,
        state="CA",
        upb=200_000,
        start=0,
        end=None,
        after=(),
        term=360,
        principal=None,
        id_prefix=None,
        **orig_changes,
    ):
        """Add a loan. Other keyword arguments replace origination fields."""
        first_number = month_number(first)
        if id_prefix is None:
            # The quarter of origination: about two months before the first payment.
            year, month = divmod(first_number - 2, 12)
            quarter = 1 if year < vintage else 4 if year > vintage else month // 3 + 1
            id_prefix = f"F{vintage % 100:02d}Q{quarter}"
        fico_range, ltv_range = SEGMENTS[seg]
        fico = self.chance.between(*fico_range) if fico is None else fico
        ltv = self.chance.between(*ltv_range) if ltv is None else ltv
        area, postal = STATES[state]
        fields = dict.fromkeys(ORIG_COLUMNS, "")
        fields.update(
            fico=str(fico),
            first_payment_date=yyyymm(first_number),
            first_time_homebuyer="N",
            maturity_date=yyyymm(first_number + term - 1),
            msa=area,
            mi_pct="25" if 80 < ltv < 999 else "0",
            units="1",
            occupancy="P",
            cltv=str(ltv),
            dti="35",
            orig_upb=str(upb),
            ltv=str(ltv),
            orig_rate={2007: "6.250", 2015: "4.000", 2020: "3.125"}[vintage],
            channel="R",
            prepay_penalty="N",
            amortization_type="FRM",
            state=state,
            property_type="SF",
            postal_code=postal,
            loan_id=self.next_id(id_prefix),
            loan_purpose="P",
            orig_term=str(term),
            num_borrowers="1",
            seller_name="EXAMPLE BANK",
            super_conforming="N",
            harp_indicator="N",
            valuation_method="2" if vintage == 2020 else "7",
            interest_only="N",
            vantage_score="9999",
        )
        orig = Row(fields)
        orig.set(**orig_changes)
        if principal is None:
            # A loan that ends with a loss keeps its balance, so the balance at removal is
            # the round amount of the worked example.
            has_loss = bool(end) and "actual_loss" in end
            principal = 0 if has_loss else money(Decimal(upb) / term)
        rows = history(orig.fields, first_number, list(path), start, end, list(after), Decimal(principal))
        loan = Loan(name, fields["loan_id"], vintage, first_number, orig, rows, seg, state)
        if end and end.get("actual_loss") and end["exit_code"] in ("02", "03", "09", "15"):
            exit_row = rows[-1 - len(after)]
            loan.loss = {
                "type": "code 15" if end["exit_code"] == "15" else "main",
                "code": end["exit_code"],
                "actual": Decimal(end["actual_loss"]),
                "removal": Decimal(end["removal_upb"]),
                "month": exit_row.fields["exit_date"],
            }
        self.loans.append(loan)
        return loan

    def example(self, rule, what, table, where, **expect):
        self.examples.append({"rule": rule, "what": what, "table": table, "where": where, "expect": expect})

    def month_example(self, rule, what, loan, month, **expect):
        """Expected values of one performance row in Silver."""
        where = {"loan_id": loan.loan_id, "report_month": f"{month}-01"}
        self.example(rule, what, "silver.loan_performance", where, **expect)

    def orig_example(self, rule, what, loan, **expect):
        """Expected values of one origination row in Silver."""
        self.example(rule, what, "silver.loan_origination", {"loan_id": loan.loan_id}, **expect)


# ---------------------------------------------------------------------------------------
# Planted cases, vintage 2007
# ---------------------------------------------------------------------------------------


def plant_2007_worked_examples(f):
    def loan(*args, **kwargs):
        return f.loan(*args, vintage=2007, **kwargs)

    # BRL-04: the only loans of segment 4 in this vintage that end with a credit exit.
    loan(
        "BRL-04: loss 28,000 on 200,000",
        "2007-02",
        ok(10) + late(1, 6),
        seg=4,
        upb=200_000,
        end=loss("09", 28_000, 200_000),
    ).defaults("2008-02", 13, NOT_AVAILABLE, WITH_LOSS)
    loan(
        "BRL-04: loss 12,000 on 100,000",
        "2007-03",
        ok(8) + late(1, 5),
        seg=4,
        upb=100_000,
        end=loss("03", 12_000, 100_000),
    ).defaults("2008-01", 11, NOT_AVAILABLE, WITH_LOSS)
    settled = loan(
        "BRL-04: credit exit without a loss value",
        "2007-03",
        ok(9) + late(1, 4),
        seg=4,
        end=left("09") | {"defect_settlement_date": "200803"},
    ).defaults("2008-02", 12, NOT_AVAILABLE, NO_LOSS_VALUE)
    settled.at("2008-03").expect("loss missing, explained by a defect settlement", "LOSS_MISSING_EXPLAINED")
    f.month_example("T-07", settled.name, settled, "2008-03", actual_loss=None, loss_missing_reason="defect_settled")

    # BRL-17: the only defaults of 2010 in this vintage.
    loan(
        "BRL-17: default in 2010 with a loss of 28,000",
        "2007-03",
        ok(36) + late(1, 6),
        seg=1,
        upb=150_000,
        end=loss("09", 28_000, 150_000),
    ).defaults("2010-05", 39, NOT_AVAILABLE, WITH_LOSS)
    loan(
        "BRL-17: default in 2010 with a gain of 3,000",
        "2007-04",
        ok(33) + late(1, 5),
        seg=2,
        upb=150_000,
        end=loss("02", -3_000, 150_000),
    ).defaults("2010-03", 36, NOT_AVAILABLE, WITH_LOSS)

    # BRL-11: the plan of the month after the default must not change the group.
    before_2014 = loan(
        "BRL-11: default in December 2013",
        "2007-02",
        ok(80) + late(1, 5),
        seg=3,
        end=left("16"),
    ).defaults("2013-12", 83, NOT_AVAILABLE, OTHER_CODE)
    before_2014.at("2014-01").set(assistance_plan="F")
    f.month_example("T-09", before_2014.name, before_2014, "2013-12", plan_available=False)
    f.month_example("T-09", before_2014.name, before_2014, "2014-01", plan_available=True)

    loan(
        "BRL-01: exit code 03 without a 90+ month",
        "2007-05",
        ok(12) + late(1, 1),
        seg=2,
        upb=120_000,
        end=loss("03", 9_000, 120_000),
    ).defaults("2008-05", 13, NOT_AVAILABLE, WITH_LOSS)

    followed = loan(
        "BRL-16: credit exit with a loss, then one more row",
        "2007-04",
        ok(20) + late(1, 5),
        seg=5,
        upb=180_000,
        end=loss("02", 15_000, 180_000),
        after=["05"],
    ).defaults("2009-02", 23, NOT_AVAILABLE, WITH_LOSS)
    followed.at("2009-05").expect("row after an exit row", "ROW_AFTER_EXIT")

    # TR-04: the source age starts again in September 2008, the calculated age continues.
    modified = loan(
        "TR-04: modified loan, default after the source age restarted",
        "2007-02",
        ok(16) + ["01", "02", "02"] + ok(8) + late(1, 3) + ok(4),
        seg=1,
        end=paid_off(),
    ).defaults("2009-07", 30, NOT_AVAILABLE, OTHER_CODE)
    restart_source_age(modified, "2008-09")
    f.month_example("TR-04", modified.name, modified, "2008-09", source_loan_age=1, loan_age_calc=20)
    f.month_example("TR-04", modified.name, modified, "2009-07", source_loan_age=11, loan_age_calc=30)

    # O3: RA comes first, so the default is recorded only in the exit month.
    loan(
        "RA before any 90+ row (two rows)",
        "2007-06",
        ok(5) + ["01", "02", "RA", "RA", "05"],
        seg=5,
        upb=140_000,
        end=loss("09", 11_000, 140_000),
    ).defaults("2008-03", 10, NOT_AVAILABLE, WITH_LOSS)


def restart_source_age(loan, month):
    """Modify the loan in this month: the source age starts again at 1."""
    modified_at = month_number(month)
    for age, row in enumerate(loan.rows[modified_at - loan.first :], start=1):
        row.set(source_loan_age=str(age), modification_flag="Y" if age == 1 else "P", step_rate_flag="N")
    loan.at(month).expect("source loan age restarts after a modification", "SOURCE_AGE_RESTARTED")


def plant_2007_origination(f):
    """One short loan per origination rule. Each loan pays off after a few months."""

    def loan(name, *, seg=3, **changes):
        return f.loan(name, "2007-04", ok(4), vintage=2007, seg=seg, end=paid_off(), **changes)

    loan("LTV 110 before 2018Q2, not HARP", ltv=110, seg=6).orig.expect("LTV above the range", "LTV_OUT_OF_RANGE")
    for name, rate in (("original rate 0", "0.000"), ("original rate 50", "50.000")):
        bad_rate = loan(name)
        bad_rate.orig.set(orig_rate=rate).expect(name, "RATE_INVALID")
        f.orig_example("T-11", name, bad_rate, orig_rate=None, orig_rate_missing_reason="out_of_range")
    edge = loan("boundary: original rate exactly 12")
    edge.orig.set(orig_rate="12.000")
    f.orig_example("VAL-05", edge.name, edge, orig_rate="12.000", max_severity="NONE")
    edge = loan("boundary: LTV 105 and CLTV 200", ltv=105, cltv="200", seg=6)
    f.orig_example("VAL-04", edge.name, edge, ltv="105", cltv="200", max_severity="NONE")

    loan("mortgage insurance missing at LTV 90", ltv=90, mi_pct="0", seg=6).orig.expect(
        "LTV above 80 without insurance", "MI_EXPECTED"
    )
    loan("term does not fit the dates", orig_term="359").orig.expect(
        "term does not fit the dates", "TERM_DATE_MISMATCH"
    )
    loan("CLTV below LTV", ltv=80, cltv="75").orig.expect("CLTV below LTV", "CLTV_BELOW_LTV")
    loan("occupancy Z").orig.set(occupancy="Z").expect("occupancy is not in the code list", "CATEGORY_MISMATCH")
    variant = loan("seller name variant", seller_name="EXAMPLE BANK NA")
    variant.orig.expect("seller name variant", "NAME_VARIANT")
    f.orig_example("T-12", variant.name, variant, seller_group="EXAMPLE BANK")

    # T-03: every placeholder code. Four of them have a tag, the others only a reason.
    for column, seg, tag in (
        ("fico", 7, "FICO_MISSING"),
        ("ltv", 7, "LTV_MISSING"),
        ("cltv", 3, "CLTV_MISSING"),
        ("dti", 3, "DTI_MISSING"),
    ):
        fico = 760 if column == "ltv" else None
        coded = loan(f"placeholder code in {column}", seg=seg, fico=fico, ltv=70)
        coded.orig.set(**{column: "9999" if column == "fico" else "999"})
        coded.orig.expect(coded.name, tag)
        f.orig_example("T-03", coded.name, coded, **{column: None, f"{column}_missing_reason": "not_available"})
    codes = {
        "mi_pct": "999",
        "units": "99",
        "property_type": "99",
        "num_borrowers": "99",
        "first_time_homebuyer": "9",
        "occupancy": "9",
        "channel": "9",
        "loan_purpose": "9",
        "postal_code": "000",
    }
    coded = loan("placeholder codes without a tag, and no MSA", **codes, msa="")
    expected = dict.fromkeys(codes)
    expected |= {f"{column}_missing_reason": "not_available" for column in codes}
    f.orig_example("T-03", coded.name, coded, **expected, max_severity="NONE")
    f.orig_example("T-13", coded.name, coded, msa=None, msa_missing_reason="not_msa_or_unknown")

    loan(
        "four tags in one row",
        seg=7,
        state="PR",
        dti="999",
        seller_name="EXAMPLE BANK NA",
    ).orig.expect(
        "four tags in one row, in the order of the rule IDs",
        "FICO_MISSING",
        "DTI_MISSING",
        "STATE_NO_SERIES",
        "NAME_VARIANT",
    )


def plant_2007_performance_values(f):
    def loan(name, path=None, *, end=None, **kwargs):
        return f.loan(name, "2007-05", path or ok(10), vintage=2007, end=end or paid_off(), **kwargs)

    rates = loan("impossible monthly rates")
    rates.at("2007-07").set(current_rate="0.000").expect("monthly rate 0", "RATE_INVALID")
    rates.at("2007-08").set(current_rate="50.000").expect("monthly rate 50", "RATE_INVALID")
    rates.at("2007-09").set(current_rate="12.000")
    f.month_example(
        "T-11", "monthly rate 50", rates, "2007-08", current_rate=None, current_rate_missing_reason="out_of_range"
    )
    f.month_example(
        "VAL-05", "boundary: monthly rate exactly 12", rates, "2007-09", current_rate="12.000", max_severity="NONE"
    )

    zero = loan("balance 0 while active")
    zero.at("2007-12").set(current_upb="0.00", interest_bearing_upb="0.00").expect(
        "balance 0 while active", "UPB_ZERO_ACTIVE"
    )
    negative = loan("negative balance")
    negative.at("2008-02").set(current_upb="-100.00", interest_bearing_upb="-100.00").expect(
        "negative balance on the exit row", "UPB_NEGATIVE"
    )

    parts = loan("balance parts do not add up")
    parts.at("2007-12").set(interest_bearing_upb="150000.00").expect(
        "balance parts do not add up after source age 6", "UPB_PARTS_MISMATCH"
    )
    parts.at("2007-08").set(current_upb="198000.00", interest_bearing_upb="197400.00")
    f.month_example("CRS-03", "boundary: parts differ by 600 at source age 4", parts, "2007-08", max_severity="NONE")
    f.month_example("T-10", parts.name, parts, "2007-10", upb_is_rounded=True)
    f.month_example("T-10", parts.name, parts, "2007-11", upb_is_rounded=False)

    # Only on an exit row, so that the active loans of every month still add up.
    loan("status ZZ").at("2008-02").set(status_code="ZZ").expect("status is not in the code list", "STATUS_NOT_LISTED")
    loan("exit code 77", end=left("77")).at("2008-02").expect(
        "exit code is not in the code list", "EXIT_CODE_NOT_LISTED"
    )
    loan("insurance flag Q").at("2007-08").set(mi_cancel_flag="Q").expect(
        "insurance flag is not in the code list", "CATEGORY_MISMATCH"
    )
    loan("plan before 2014").at("2007-12").set(assistance_plan="R").expect(
        "assistance plan before January 2014", "PLAN_BEFORE_2014"
    )

    loan("exit date 2 months early").at("2008-02").set(exit_date="200712").expect(
        "exit date 2 months before the reporting month", "EXIT_DATE_DIFF"
    )
    edge = loan("boundary: exit date 1 month early")
    edge.at("2008-02").set(exit_date="200801")
    f.month_example("CRS-07", edge.name, edge, "2008-02", max_severity="NONE")

    past = f.loan("negative remaining months", "2007-03", ok(63), vintage=2007, term=60, principal=1000, end=paid_off())
    f.month_example("T-02", past.name, past, "2012-04", remaining_months=-2, max_severity="NONE")


def plant_2007_losses(f):
    """Loans that default in January 2008 and end in February 2008, except one."""

    def loan(name, end, seg):
        planted = f.loan(name, "2007-05", ok(6) + late(1, 4), vintage=2007, seg=seg, upb=130_000, end=end)
        has_loss = "actual_loss" in end
        planted.defaults("2008-01", 9, NOT_AVAILABLE, WITH_LOSS if has_loss else NO_LOSS_VALUE)
        return planted

    for name, end, seg, tag in (
        ("sales proceeds above 0", loss("09", 7_000, 130_000, proceeds=250), 1, "LOSS_SIGN_UNUSUAL"),
        ("non-MI recoveries above 0", loss("09", 7_100, 130_000, non_mi=300), 2, "LOSS_SIGN_UNUSUAL"),
        ("total expenses below 0", loss("02", 7_200, 130_000, expenses=(-900, 100, 100, 100)), 3, "LOSS_SIGN_UNUSUAL"),
        ("loss parts differ by 0.02", loss("09", 7_300, 130_000, parts_off="0.02"), 5, "LOSS_PARTS_MISMATCH"),
        ("expense parts differ by 0.02", loss("09", 7_400, 130_000, expenses_off="0.02"), 6, "LOSS_PARTS_MISMATCH"),
    ):
        loan(name, end, seg).at("2008-02").expect(name, tag)
    edge = loan("boundary: loss parts differ by 0.01", loss("03", 7_500, 130_000, parts_off="0.01"), 3)
    f.month_example("CRS-06", edge.name, edge, "2008-02", actual_loss="7500.00", max_severity="NONE")

    unexplained = loan("credit exit without a loss value and without a reason", left("03"), 2)
    unexplained.at("2008-02").expect(unexplained.name, "LOSS_MISSING_UNEXPLAINED")
    f.month_example(
        "T-07", unexplained.name, unexplained, "2008-02", actual_loss=None, loss_missing_reason="unexplained"
    )

    f.loan(
        "loss on a paid-off loan",
        "2007-05",
        ok(6),
        vintage=2007,
        upb=130_000,
        end=loss("01", 500, 130_000),
    ).at("2007-10").expect("loss with exit code 01", "LOSS_WRONG_CODE")


def plant_2007_order_of_months(f):
    def loan(name, path, **kwargs):
        return f.loan(name, "2007-06", path, vintage=2007, end=paid_off(), **kwargs)

    jump = loan("status 01 to 03 in one month", ok(5) + ["01", "03", "04"] + ok(2), seg=1)
    jump.at("2007-12").expect("status jumps from 01 to 03", "STATUS_JUMP")
    jump.defaults("2007-12", 7, NOT_AVAILABLE, OTHER_CODE)

    gap = loan("status 01 to 03 across a missing month", ok(5) + ["01"] + GAP + ["03"] + ok(2), seg=6)
    gap.at("2008-01").expect("status 01 to 03 across a missing month: a gap, not a jump", "MONTH_GAP")
    gap.defaults("2008-01", 8, NOT_AVAILABLE, OTHER_CODE)

    loan("first record 13 months after the first payment", ok(4), start=13).at("2008-07").expect(
        "first record 13 months after the first payment", "LATE_ENTRY"
    )
    edge = loan("boundary: first record 12 months after the first payment", ok(4), start=12)
    f.month_example("BUS-05", edge.name, edge, "2008-06", max_severity="NONE")


def plant_2007_quarantine(f):
    def loan(name, **kwargs):
        return f.loan(name, "2007-07", ok(5), vintage=2007, end=paid_off(), **kwargs)

    def extra_orig(row):
        f.extra_orig.append((2007, row))
        return row

    def extra_perf(row):
        f.extra_perf.append((2007, row))
        return row

    # Keys that are missing. The extra lines copy a good line, so only the key is wrong.
    base = loan("parent of the extra lines without a usable key")
    extra_orig(base.orig.copy()).set(loan_id="").reject("origination row without a loan ID", MISSING_KEY)
    extra_perf(base.at("2007-08").copy()).set(loan_id="").reject("performance row without a loan ID", MISSING_KEY)
    extra_perf(base.at("2007-08").copy()).set(report_month="").reject(
        "performance row without a reporting month", MISSING_KEY
    )
    extra_perf(base.at("2007-08").copy()).set(report_month="200713").reject(
        "month 13 in a reporting month", INVALID_DATE
    )

    # Duplicates. The copy stands at the end of the file, so the first line stays.
    twice = loan("origination row twice, identical")
    extra_orig(twice.orig.copy()).reject("second copy of an origination row", DUPLICATE_LOAN)
    differs = loan("origination row twice, different")
    differs.reject("origination row twice, different", DUPLICATE_LOAN)
    extra_orig(differs.orig.copy()).set(orig_upb="201000").reject("origination row twice, different", DUPLICATE_LOAN)
    twice = loan("loan-month twice, identical")
    extra_perf(twice.at("2007-09").copy()).reject("second copy of a performance row", DUPLICATE_LOAN_MONTH)
    differs = loan("loan-month twice, different")
    extra_perf(differs.at("2007-09").copy()).set(current_rate="6.500").reject(
        "loan-month twice, different", DUPLICATE_LOAN_MONTH
    )
    differs.at("2007-09").reject("loan-month twice, different", DUPLICATE_LOAN_MONTH)
    differs.at("2007-10").expect("gap left by two quarantined rows", "MONTH_GAP")

    # Performance without origination. This ID is in no origination file.
    unknown_id = f.next_id("F07Q2")
    for month in ("2007-07", "2007-08"):
        extra_perf(base.at(month).copy()).set(loan_id=unknown_id).reject("performance row without origination", ORPHAN)
    extra_perf(base.at("2007-09").copy()).set(loan_id=unknown_id, current_upb="abc").reject(
        "text in a number and no origination: two rules", INVALID_NUMBER, ORPHAN
    )


# ---------------------------------------------------------------------------------------
# Planted cases, vintage 2015
# ---------------------------------------------------------------------------------------


def plant_2015_worked_examples(f):
    def loan(*args, **kwargs):
        return f.loan(*args, vintage=2015, **kwargs)

    loan(
        "BRL-01, 03, 16: 90 days late in May 2018, sold in December 2018",
        "2015-06",
        ok(33) + late(1, 10),
        seg=2,
        upb=160_000,
        end=loss("15", 20_000, 160_000),
    ).defaults("2018-05", 36, OUTSIDE, SOLD)
    # The default falls exactly on loan age 60, the age that BRL-05 compares.
    loan(
        "BRL-13: default in 2020, loss recorded in 2022",
        "2015-07",
        ok(57) + late(1, 24),
        seg=4,
        upb=170_000,
        end=loss("09", 35_000, 170_000),
    ).defaults("2020-06", 60, OUTSIDE, WITH_LOSS)

    for fico, ltv, segment in (
        (700, 85, 5),
        (679, 80, 1),
        (680, 80, 2),
        (739, 80, 2),
        (740, 80, 3),
        (679, 81, 4),
        (680, 81, 5),
        (739, 81, 5),
        (740, 81, 6),
    ):
        edge = loan(
            f"BRL-08: FICO {fico} with LTV {ltv}", "2015-10", ok(12), seg=segment, fico=fico, ltv=ltv, end=paid_off()
        )
        f.example("BRL-08", edge.name, "gold.dim_loan", {"loan_id": edge.loan_id}, segment_key=segment)


def plant_2015_june_2016(f):
    """BRL-14: the 4 XX, 1 RA and 14 late loans of June 2016. Age 8 is June 2016."""

    def loan(name, path, **kwargs):
        return f.loan(f"BRL-14: {name}", "2015-11", path, vintage=2015, **kwargs)

    for number in range(4):
        loan("status XX in June 2016", ok(7) + ["XX"] + ok(2), seg=number + 1, end=paid_off())
    loan(
        "status RA in June 2016",
        ok(4) + late(1, 3) + ["RA", "RA", "RA"],
        seg=1,
        upb=110_000,
        end=loss("09", 13_000, 110_000),
    ).defaults("2016-05", 7, OUTSIDE, WITH_LOSS)
    for number in range(9):
        loan("30 days late in June 2016", ok(7) + late(1, 1) + ok(3), seg=number % 6 + 1, end=paid_off())
    for number in range(2):
        loan("60 days late in June 2016", ok(6) + late(1, 2) + ok(3), seg=number + 3, end=paid_off())
    loan(
        "90 days late in June 2016, then a loss",
        ok(5) + late(1, 6),
        seg=6,
        upb=190_000,
        end=loss("02", 21_000, 190_000),
    ).defaults("2016-06", 8, OUTSIDE, WITH_LOSS)
    loan("90 days late in June 2016, then paid off", ok(5) + late(1, 3) + ok(3), seg=5, end=paid_off()).defaults(
        "2016-06", 8, OUTSIDE, OTHER_CODE
    )
    loan("120 days late in June 2016, then sold", ok(4) + late(1, 6), seg=3, end=left("16")).defaults(
        "2016-05", 7, OUTSIDE, OTHER_CODE
    )


def plant_2015_errors(f):
    """These loans end before June 2016. The file is shuffled, so the order rules are hard."""

    def loan(name, path=None, first="2015-04", **kwargs):
        return f.loan(name, first, path or ok(8), vintage=2015, end=paid_off(), **kwargs)

    harp = loan(
        "HARP loan without DTI, LTV 110 and no insurance",
        seg=6,
        ltv=110,
        dti="999",
        mi_pct="0",
        harp_indicator="Y",
        pre_harp_loan_id=f.next_id("F05Q2"),
    )
    harp.orig.expect("HARP loan without DTI", "DTI_NOT_APPLICABLE")
    f.orig_example("T-04", harp.name, harp, dti=None, dti_missing_reason="not_applicable_harp", ltv="110")

    loan("loan ID of another year", id_prefix="F16Q3").orig.expect(
        "year in the loan ID is not the vintage", "INVALID_LOAN_ID"
    )
    loan("loan ID with quarter 5", id_prefix="F15Q5").orig.expect("loan ID has the wrong format", "INVALID_LOAN_ID")

    jump = loan("shuffled file: status 01 to 03", ok(5) + ["01", "03", "00"], seg=2)
    jump.at("2015-10").expect("shuffled file: status jumps from 01 to 03", "STATUS_JUMP")
    jump.defaults("2015-10", 7, OUTSIDE, OTHER_CODE)
    loan("shuffled file: missing month", ok(4) + GAP + ok(3)).at("2015-09").expect(
        "shuffled file: missing month", "MONTH_GAP"
    )
    loan("shuffled file: late entry", ok(2), first="2015-03", start=13).at("2016-04").expect(
        "shuffled file: first record 13 months after the first payment", "LATE_ENTRY"
    )
    restart_source_age(loan("shuffled file: modified loan", ok(12)), "2015-11")

    text = loan("text in a monthly balance")
    text.at("2015-08").set(current_upb="abc").reject("text in a monthly balance", INVALID_NUMBER)
    text.at("2015-09").expect("gap left by one quarantined row", "MONTH_GAP")
    loan("first payment month 13").reject("month 13 in the first payment date", INVALID_DATE).orig.set(
        first_payment_date="201513"
    )


# ---------------------------------------------------------------------------------------
# Planted cases, vintage 2020
# ---------------------------------------------------------------------------------------


def plant_2020(f):
    """All loans are in segment 5 or 6, because the other segments have an exact size."""

    def loan(*args, seg=5, **kwargs):
        return f.loan(*args, vintage=2020, seg=seg, **kwargs)

    # Plan F in several months of 2020: the loan counts once in that year.
    covid = loan(
        "BRL-11: default in May 2020 with plan F",
        "2020-02",
        ok(1) + late(1, 6) + ok(70),
    ).defaults("2020-05", 4, DURING, RECOVERED)
    for month in ("2020-04", "2020-05", "2020-06", "2020-07", "2020-08"):
        covid.at(month).set(assistance_plan="F")

    # BRL-09: forbearance and 60 days late, but never 90 days late: no default.
    january = loan(
        "BRL-12: plan F in January and February 2024", "2021-01", ok(35) + ["01", "02", "02"] + ok(3), end=paid_off()
    )
    for month in ("2024-01", "2024-02"):
        january.at(month).set(assistance_plan="F")
    border = loan(
        "BRL-12: plan F in October and November 2023", "2021-01", ok(33) + ["01", "01"] + ok(2), end=paid_off()
    )
    for month in ("2023-10", "2023-11"):
        border.at(month).set(assistance_plan="F")

    # The last record of these loans is the cut-off month, June 2026.
    loan(
        "BRL-16: still late at the cut-off",
        "2020-12",
        ok(62) + late(1, 5),
    ).defaults("2026-04", 65, OUTSIDE, STILL_LATE)
    loan(
        "BRL-16: RA at the cut-off",
        "2020-12",
        ok(60) + late(1, 4) + ["RA"] * 3,
    ).defaults("2026-02", 63, OUTSIDE, STILL_RA)
    loan(
        "O1: too young for age 60, XX at the cut-off",
        "2022-01",
        ok(48) + late(1, 4) + ["XX"] * 2,
        seg=6,
    ).defaults("2026-03", 51, OUTSIDE, STILL_XX)
    current = loan("active and on time until the cut-off", "2020-07", ok(72), seg=6)
    current.at("2021-01").set(eltv="999")
    f.month_example(
        "T-03",
        "placeholder code in eltv",
        current,
        "2021-01",
        eltv=None,
        eltv_missing_reason="not_available",
        max_severity="NONE",
    )
    f.example("BRL-16", current.name, "gold.fact_exit", {"loan_id": current.loan_id}, exit_code="not ended")

    # An empty loss is explained for exits from April 2026. March 2026 is one month too early.
    near = loan("loss missing close to the cut-off", "2020-12", ok(60) + late(1, 6), end=left("09")).defaults(
        "2026-02", 63, OUTSIDE, NO_LOSS_VALUE
    )
    near.at("2026-05").expect("loss missing close to the cut-off", "LOSS_MISSING_EXPLAINED")
    f.month_example("T-07", near.name, near, "2026-05", loss_missing_reason="near_cutoff")
    early = loan("loss missing one month before that period", "2020-12", ok(60) + late(1, 4), end=left("02")).defaults(
        "2026-02", 63, OUTSIDE, NO_LOSS_VALUE
    )
    early.at("2026-03").expect("loss missing, exit in March 2026", "LOSS_MISSING_UNEXPLAINED")
    f.month_example("T-07", early.name, early, "2026-03", loss_missing_reason="unexplained")

    edge = loan("boundary: LTV 110 is allowed from 2018Q2", "2020-07", ok(5), seg=6, ltv=110, end=paid_off())
    f.orig_example("VAL-04", edge.name, edge, ltv="110", max_severity="NONE")
    loan("text in the original balance", "2020-05", ok(4), end=paid_off()).reject(
        "text in the original balance", INVALID_NUMBER
    ).orig.set(orig_upb="abc")


# ---------------------------------------------------------------------------------------
# Filler loans, which bring the groups to their exact size
# ---------------------------------------------------------------------------------------


def fill_2007(f):
    for _ in range(40):
        first = month_number("2007-02") + f.chance.between(0, 12)
        f.loan(
            "filler",
            iso_date(first)[:7],
            ok(f.chance.between(4, 14)),
            vintage=2007,
            seg=f.chance.between(1, 6),
            state=f.chance.pick(["CA", "OH", "TX", "VT", "WY"]),
            upb=f.chance.between(80, 400) * 1000,
            end=paid_off(),
        )


def fill_2015(f):
    """Bring June 2016 to exactly 200 active loans. All filler loans pay on time."""
    june = month_number("2016-06")
    planted = active_loans(f, 2015, "2016-06")
    for _ in range(200 - len(planted)):
        first = month_number("2015-08") + f.chance.between(0, 6)
        months = june - first + 1 + f.chance.between(1, 6)
        f.loan(
            "filler",
            iso_date(first)[:7],
            ok(months),
            vintage=2015,
            seg=f.chance.between(1, 6),
            state=f.chance.pick(["CA", "OH", "TX", "VT", "WY"]),
            upb=f.chance.between(80, 400) * 1000,
            end=paid_off(),
        )


# Loans of March 2021 in the delinquency denominator, and loans of the 2020 vintage.
STATE_SIZES = {"WY": 9, "VT": 10, "PR": 4, "OH": 99, "TX": 100}
SEGMENT_SIZES = {1: 9, 2: 10, 3: 99, 4: 100, 5: 24, 6: 24, 7: 3}


def fill_2020(f):
    """Bring the segments of 2020 and the states of March 2021 to their exact size.

    The planted loans of 2015 and 2020 are all in California, which has no exact size, so
    every loan of the other states in that month comes from here.
    """
    # These loans are late in March 2021: state, segment, months late.
    late_loans = [("WY", 1, 3), ("VT", 2, 1), ("PR", 4, 1), ("OH", 3, 1), ("OH", 4, 2), ("TX", 4, 4), ("TX", 5, 1)]
    states = dict(STATE_SIZES)
    segments = dict(SEGMENT_SIZES)
    for loan in f.loans:
        if loan.vintage == 2020 and loan.clean:
            segments[loan.segment] -= 1
    for state, seg, _ in late_loans:
        states[state] -= 1
        segments[seg] -= 1

    march = month_number("2021-03")
    for state, seg, status in late_loans:
        first = iso_date(march - status)[:7]
        name = f"late in March 2021: {state}, {30 * status} days"
        if state == "WY":  # the one default among the loans of segments 1 and 7
            loan = f.loan(
                name,
                first,
                ok(1) + late(1, 6),
                vintage=2020,
                seg=seg,
                state=state,
                upb=150_000,
                end=loss("02", 16_000, 150_000),
            )
            loan.defaults("2021-03", 4, OUTSIDE, WITH_LOSS)
        else:
            loan = f.loan(
                name, first, ok(1) + late(1, status) + ok(4), vintage=2020, seg=seg, state=state, end=paid_off()
            )
            if status == 4:
                loan.defaults("2021-02", 4, OUTSIDE, OTHER_CODE)
        tag_filler(loan)

    segment_list = [seg for seg, count in segments.items() for _ in range(count)]
    state_list = [state for state, count in states.items() for _ in range(count)]
    state_list += ["CA"] * (len(segment_list) - len(state_list))
    for state, seg in zip(state_list, f.chance.shuffle(segment_list), strict=True):
        first = march - f.chance.between(1, 5)
        months = march - first + 1 + f.chance.between(1, 6)
        tag_filler(
            f.loan(
                "filler",
                iso_date(first)[:7],
                ok(months),
                vintage=2020,
                seg=seg,
                state=state,
                upb=f.chance.between(80, 400) * 1000,
                end=paid_off(),
            )
        )


def tag_filler(loan):
    """Loans without a FICO score and loans in Puerto Rico are never without a tag."""
    if loan.segment == 7 and loan.state == "PR":
        loan.orig.expect("no FICO score, state without unemployment series", "FICO_MISSING", "STATE_NO_SERIES")
    elif loan.segment == 7:
        loan.orig.expect("no FICO score", "FICO_MISSING")
    elif loan.state == "PR":
        loan.orig.expect("state without unemployment series", "STATE_NO_SERIES")


def active_loans(f, vintage, month):
    """Rows without an exit code of clean loans in one month."""
    wanted = yyyymm(month_number(month))
    return [
        row
        for loan in f.loans
        if loan.vintage == vintage and loan.clean
        for row in loan.rows
        if row.fields["report_month"] == wanted and not row.fields["exit_code"] and not row.quarantine
    ]


# ---------------------------------------------------------------------------------------
# Economic files
# ---------------------------------------------------------------------------------------

STATE_FIPS = (
    1, 2, 4, 5, 6, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
    29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 44, 45, 46, 47, 48, 49, 50, 51, 53,
    54, 55, 56,
)  # fmt: skip
TEXAS = 48
MONTH_NAMES = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

# Planted values for March 2021: their average is (3.02 + 3.05 + 3.09 + 3.17) / 4 = 3.0825.
MARCH_2021_WEEKS = {
    "2021-03-04": "3.02", "2021-03-11": "3.05", "2021-03-18": "3.09", "2021-03-25": "3.17",
}  # fmt: skip


def mortgage_rate_lines():
    lines = ["observation_date,MORTGAGE30US"]
    first_week = datetime.date(2007, 1, 4)
    for week in range(1017):
        day = (first_week + datetime.timedelta(weeks=week)).isoformat()
        # A wave between 2.65 and 7.79, in whole hundredths.
        hundredths = 265 + abs(week * 7 % 1028 - 514)
        lines.append(f"{day},{MARCH_2021_WEEKS.get(day, money(Decimal(hundredths) / 100))}")
    return lines


def unemployment_series(fips):
    data = []
    for number in range(month_number(CUT_OFF), month_number("2007-01") - 1, -1):
        year, month = divmod(number, 12)
        entry = {
            "year": str(year),
            "period": f"M{month + 1:02d}",
            "periodName": MONTH_NAMES[month],
        }
        if number == month_number(CUT_OFF):
            entry["latest"] = "true"
        tenths = 20 + (fips * 7 + number * 3) % 100
        entry["value"] = f"{tenths // 10}.{tenths % 10}"
        entry["footnotes"] = [{}]
        if (year, month + 1) == (2025, 10):
            entry["value"] = "-"
            entry["footnotes"] = [{"code": "X", "text": "Data not available (made-up note)."}]
        if (fips, year, month + 1) == (TEXAS, 2021, 3):
            entry["value"] = "6.9"
        data.append(entry)
    return {"seriesID": f"LASST{fips:02d}0000000000003", "data": data}


def bls_response(fips_codes):
    return {
        "status": "REQUEST_SUCCEEDED",
        "responseTime": 100,
        "message": [],
        "Results": {"series": [unemployment_series(fips) for fips in fips_codes]},
    }


# ---------------------------------------------------------------------------------------
# Expected results of the Gold tables
# ---------------------------------------------------------------------------------------


def add_worked_examples(f):
    """Numbers typed by hand from section 9.4 of the build specification."""

    def june_2016(measure, numerator, denominator, loans, value):
        f.example(
            "BRL-14",
            "200 active loans: 4 XX, 1 RA, 14 at 30+, 3 of them at 90+",
            "gold.agg_delinquency_month",
            {"vintage": 2015, "month_key": "2016-06-01", "measure": measure},
            numerator=numerator,
            denominator=denominator,
            loans_behind=loans,
            value=value,
        )

    june_2016("active_loans", "200.00", "1.00", 200, "200.000000")
    june_2016("loans_xx", "4.00", "1.00", 4, "4.000000")
    june_2016("loans_ra", "1.00", "1.00", 1, "1.000000")
    june_2016("rate_30_plus_loans", "14.00", "195.00", 195, "0.071795")
    june_2016("rate_90_plus_loans", "3.00", "195.00", 195, "0.015385")

    def segment_4(measure, numerator, denominator, loans, value):
        f.example(
            "BRL-04",
            "losses of 28,000 and 12,000 on 200,000 and 100,000",
            "gold.agg_loss_segment",
            {"vintage": 2007, "segment_key": 4, "loss_type": "main", "measure": measure},
            numerator=numerator,
            denominator=denominator,
            loans_behind=loans,
            value=value,
        )

    segment_4("total_loss", "40000.00", "1.00", 2, "40000.000000")
    segment_4("average_loss", "40000.00", "2.00", 2, "20000.000000")
    segment_4("severity", "40000.00", "300000.00", 2, "0.133333")
    segment_4("loans_with_loss", "2.00", "1.00", 2, "2.000000")
    segment_4("credit_exits_without_loss", "1.00", "1.00", 1, "1.000000")

    def forbearance(rule, what, vintage, year, group, measure, value):
        f.example(
            rule,
            what,
            "gold.agg_forbearance_year",
            {"vintage": vintage, "year": year, "forbearance_group": group, "measure": measure},
            value=value,
        )

    what = "losses of 28,000 and -3,000: one led to a loss"
    forbearance("BRL-17", what, 2007, 2010, NOT_AVAILABLE, "defaults", "2.000000")
    forbearance("BRL-17", what, 2007, 2010, NOT_AVAILABLE, "defaults_led_to_loss", "1.000000")
    forbearance("BRL-17", what, 2007, 2010, NOT_AVAILABLE, "net_loss", "25000.000000")
    what = "default in 2020, loss recorded in 2022: reported under 2020"
    forbearance("BRL-13", what, 2015, 2020, OUTSIDE, "defaults", "1.000000")
    forbearance("BRL-13", what, 2015, 2020, OUTSIDE, "net_loss", "35000.000000")
    for year, loans, in_period, what in (
        (2020, "1.000000", "1.000000", "plan F in five months of 2020: the loan counts once"),
        (2023, "1.000000", "1.000000", "plan F in October and November 2023"),
        (2024, "1.000000", "0.000000", "plan F in January and February 2024: outside COVID-19"),
    ):
        forbearance("BRL-12", what, 2020, year, "in forbearance", "loans_in_forbearance", loans)
        forbearance("BRL-12", what, 2020, year, "in forbearance", "loans_in_forbearance_covid_period", in_period)

    for month, inside in (
        ("2020-02-01", False),
        ("2020-03-01", True),
        ("2023-10-01", True),
        ("2023-11-01", False),
    ):
        f.example(
            "BRL-12",
            "boundary of the COVID-19 policy period",
            "gold.dim_month",
            {"month_key": month},
            in_covid_policy_period=inside,
        )

    # March 2021 by state. Late loans: see fill_2020.
    for state, late_30, late_90, loans in (
        ("WY", 1, 1, 9),
        ("VT", 1, 0, 10),
        ("PR", 1, 0, 4),
        ("OH", 2, 0, 99),
        ("TX", 2, 1, 100),
    ):
        for measure, count in (("rate_30_plus_loans", late_30), ("rate_90_plus_loans", late_90)):
            where = {"state_key": state, "month_key": "2021-03-01", "measure": measure}
            f.example(
                "BRL-10",
                f"{loans} loans in {state}",
                "gold.agg_state_month",
                where,
                numerator=money(count),
                denominator=money(loans),
                loans_behind=loans,
                value=ratio(count, loans),
                low_observations=loans < 100,
            )
        f.example(
            "BRL-18",
            f"{loans} loans in {state}",
            "gold.pub_state_month",
            {"state_key": state, "month_key": "2021-03-01", "measure": "rate_30_plus_loans"},
            is_hidden=loans < 10,
        )

    economy = {"state_key": "TX", "month_key": "2021-03-01"}
    f.example(
        "T-17",
        "average of the four weeks of March 2021",
        "gold.fact_state_economy_month",
        economy,
        unemployment_rate="6.9",
        mortgage_rate="3.0825",
    )
    f.example(
        "T-17",
        "economic values are fractions",
        "gold.agg_state_month",
        economy | {"measure": "unemployment_rate"},
        value="0.069000",
    )
    f.example(
        "T-17",
        "economic values are fractions",
        "gold.agg_state_month",
        economy | {"measure": "mortgage_rate"},
        value="0.030825",
    )
    for state, month, what in (
        ("PR", "2021-03-01", "no unemployment series for Puerto Rico"),
        ("CA", "2025-10-01", "no unemployment value for October 2025"),
    ):
        f.example(
            "T-16",
            what,
            "gold.agg_state_month",
            {"state_key": state, "month_key": month, "measure": "unemployment_rate"},
            value=None,
        )


def add_loan_examples(f):
    """The default and the loss that were stated by hand for each planted loan."""
    for loan in f.loans:
        where = {"loan_id": loan.loan_id}
        if loan.default:
            f.example(
                "BRL-01, 11, 16",
                loan.name,
                "gold.fact_default",
                where,
                default_month=f"{loan.default['month']}-01",
                default_year=int(loan.default["month"][:4]),
                default_loan_age=loan.default["age"],
                forbearance_group=loan.default["group"],
                outcome=loan.default["outcome"],
                led_to_loss=led_to_loss(loan),
            )
        if loan.loss:
            month = loan.loss["month"]
            f.example(
                "BRL-03",
                loan.name,
                "gold.fact_loss",
                where,
                loss_type=loan.loss["type"],
                exit_code=loan.loss["code"],
                actual_loss=money(loan.loss["actual"]),
                removal_upb=money(loan.loss["removal"]),
                loss_month=f"{month[:4]}-{month[4:]}-01",
            )
            f.example("BRL-16", loan.name, "gold.fact_exit", where, exit_code=loan.loss["code"])


def led_to_loss(loan):
    return bool(loan.loss) and loan.loss["type"] == "main" and loan.loss["actual"] > 0


def add_group_examples(f):
    """Totals per group: sums of the facts stated by hand for each loan."""
    for vintage in (2007, 2015, 2020):
        loans = [loan for loan in f.loans if loan.vintage == vintage and loan.clean]
        defaulted = [loan for loan in loans if loan.default]

        for segment in range(8):
            group = [loan for loan in loans if segment in (0, loan.segment)]
            if not group:
                continue  # 2015 has no loan in segment Unknown
            for age in (1, 59, 60):
                count = sum(1 for loan in group if loan.default and loan.default["age"] <= age)
                extra = {}
                if segment == 0:
                    # Only the loan of case O1 cannot reach age 60 before the cut-off.
                    too_young = 1 if vintage == 2020 and age > 54 else 0
                    extra = {"age_complete": not too_young, "loans_below_age": too_young}
                f.example(
                    "BRL-05, 10, 15",
                    f"segment {segment} at loan age {age}",
                    "gold.agg_default_curve",
                    {"vintage": vintage, "segment_key": segment, "loan_age": age, "measure": "cumulative_default_rate"},
                    numerator=money(count),
                    denominator=money(len(group)),
                    loans_behind=len(group),
                    value=ratio(count, len(group)),
                    low_observations=len(group) < 100,
                    **extra,
                )

            main = [loan for loan in group if loan.loss and loan.loss["type"] == "main"]
            if main:
                total = sum(loan.loss["actual"] for loan in main)
                removal = sum(loan.loss["removal"] for loan in main)
                for measure, below in (("total_loss", 1), ("average_loss", len(main)), ("severity", removal)):
                    f.example(
                        "BRL-03, 04",
                        f"main losses of segment {segment}",
                        "gold.agg_loss_segment",
                        {"vintage": vintage, "segment_key": segment, "loss_type": "main", "measure": measure},
                        numerator=money(total),
                        denominator=money(below),
                        loans_behind=len(main),
                        value=ratio(total, below),
                    )

        outcomes = Counter((int(loan.default["month"][:4]), loan.default["outcome"]) for loan in defaulted)
        for (year, outcome), count in sorted(outcomes.items()):
            f.example(
                "BRL-16",
                "defaults by year and outcome",
                "gold.agg_default_outcome",
                {"vintage": vintage, "default_year": year, "outcome": outcome, "measure": "defaults"},
                value=ratio(count, 1),
            )

        exits = Counter(exit_code_of(loan) for loan in loans)
        for code, count in sorted(exits.items()):
            f.example(
                "BRL-16",
                "loans by exit code",
                "gold.agg_exit",
                {"vintage": vintage, "exit_code": code, "measure": "loans"},
                value=ratio(count, 1),
            )

    # Segments 1 and 7 are too small. Their sum follows from the others, and one public credit exit in segment 1 would
    # then give both rates away. So segment 2 must be hidden as well, although it has 10 loans.
    for segment, hidden in ((1, True), (2, True), (3, False), (4, False), (7, True)):
        f.example(
            "BRL-18",
            f"segment {segment} of 2020: {SEGMENT_SIZES[segment]} loans",
            "gold.pub_default_curve",
            {"vintage": 2020, "segment_key": segment, "loan_age": 60, "measure": "cumulative_default_rate"},
            is_hidden=hidden,
        )
    f.example(
        "BRL-03",
        "code 15 losses stay on their own line",
        "gold.agg_loss_segment",
        {"vintage": 2015, "segment_key": 0, "loss_type": "code 15", "measure": "total_loss"},
        numerator="20000.00",
        value="20000.000000",
    )
    f.example(
        "O2",
        "one loan of 2007 enters late",
        "gold.agg_default_curve",
        {"vintage": 2007, "segment_key": 0, "loan_age": 60, "measure": "cumulative_default_rate"},
        late_entry_loans=1,
    )


def exit_code_of(loan):
    codes = [row.fields["exit_code"] for row in loan.rows if row.fields["exit_code"]]
    return codes[-1] if codes else "not ended"


# ---------------------------------------------------------------------------------------
# Writing the files
# ---------------------------------------------------------------------------------------


def make_fixture(seed):
    f = Fixture(seed)
    plant_2007_worked_examples(f)
    plant_2007_origination(f)
    plant_2007_performance_values(f)
    plant_2007_losses(f)
    plant_2007_order_of_months(f)
    plant_2007_quarantine(f)
    plant_2015_worked_examples(f)
    plant_2015_june_2016(f)
    plant_2015_errors(f)
    plant_2020(f)
    fill_2007(f)
    fill_2015(f)
    fill_2020(f)
    add_worked_examples(f)
    add_loan_examples(f)
    add_group_examples(f)
    return f


def file_rows(f):
    """The rows of the six loan files in their final order."""
    files = {}
    for vintage in (2007, 2015, 2020):
        loans = [loan for loan in f.loans if loan.vintage == vintage]
        orig = [loan.orig for loan in loans]
        orig += [row for year, row in f.extra_orig if year == vintage]
        perf = [row for loan in loans for row in loan.rows]
        perf += [row for year, row in f.extra_perf if year == vintage]
        if vintage == 2015:
            perf = f.chance.shuffle(perf)
        files[f"sample_orig_{vintage}.txt"] = orig
        files[f"sample_perf_{vintage}.txt"] = perf
    return files


def expected_results(f, files, rejected):
    rows = [
        {
            "case": row.case,
            "source_file": name,
            "line_no": line_no,
            "error_tags": None if row.quarantine else row.tags,
            "quarantine": [{"rule_id": rule, "tag": tag} for rule, tag in row.quarantine],
        }
        for name, file in files.items()
        for line_no, row in enumerate(file, start=1)
        if row.tags or row.quarantine
    ]
    vintages = {}
    for vintage in (2007, 2015, 2020):
        loans = [loan for loan in f.loans if loan.vintage == vintage]
        vintages[str(vintage)] = {
            "distinct_loans": len(loans),
            "clean_loans": sum(loan.clean for loan in loans),
        }
    return {
        "files": {
            name: {
                "vintage": int(name[12:16]),
                "kind": "origination" if "orig" in name else "performance",
                "lines": len(file),
            }
            for name, file in files.items()
        },
        "vintages": vintages,
        "rows": rows,
        # Counted by hand from the planted cases. BUS-07 counts loans, the others count rows.
        "ops_counts": {
            "SEGMENT_UNKNOWN": {"2007": 3, "2015": 0, "2020": 3},
            "RA_BEFORE_90": {"2007": 2, "2015": 0, "2020": 0},
            "CREDIT_EXIT_NOT_90": {"2007": 1, "2015": 0, "2020": 0},
        },
        "examples": f.examples,
        "rejected_files": rejected,
    }


def write_lines(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="ascii", newline="\n")


def write_fixture(out, seed):
    f = make_fixture(seed)
    files = file_rows(f)
    texts = {name: [row.line() for row in rows] for name, rows in files.items()}
    for name, lines in texts.items():
        write_lines(out / name, lines)

    # SCH-01: one line in the middle has lost its last column.
    bad = list(texts["sample_perf_2007.txt"])
    middle = len(bad) // 2
    bad[middle] = bad[middle].rpartition("|")[0]
    write_lines(out / "bad" / "sample_perf_2007.txt", bad)

    # R4: the same file name with other content. The last loan of the vintage is a filler loan.
    changed = list(texts["sample_orig_2007.txt"])
    filler = [loan for loan in f.loans if loan.vintage == 2007][-1]
    position = files["sample_orig_2007.txt"].index(filler.orig)
    row = filler.orig.copy()
    row.set(orig_upb=str(int(row.fields["orig_upb"]) + 1000))
    changed[position] = row.line()
    write_lines(out / "changed" / "sample_orig_2007.txt", changed)

    write_lines(out / "weekly,_ending_thursday.csv", mortgage_rate_lines())
    bls = out / "bls" / "retrieved_at=20261231T000000Z"
    for number, fips_codes in enumerate((STATE_FIPS[:50], STATE_FIPS[50:]), start=1):
        response = json.dumps(bls_response(fips_codes), separators=(",", ":"))
        write_lines(bls / f"part-{number}.json", [response])

    rejected = [
        {
            "case": "one line has lost its last column",
            "source_file": "bad/sample_perf_2007.txt",
            "line_no": middle + 1,
            "rule_id": "SCH-01",
            "tag": "LAYOUT_MISMATCH",
        },
        {
            "case": "same file name, other content",
            "source_file": "changed/sample_orig_2007.txt",
            "line_no": position + 1,
            "rule_id": "R4",
            "tag": None,
        },
    ]
    expected = expected_results(f, files, rejected)
    write_lines(out / "expected.json", [json.dumps(expected, indent=1, sort_keys=True)])
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make the made-up loan data for the tests.")
    parser.add_argument("--out", required=True, type=Path, help="folder for the files")
    parser.add_argument("--seed", type=int, default=48)
    args = parser.parse_args(argv)
    expected = write_fixture(args.out, args.seed)
    for name, facts in expected["files"].items():
        print(f"{name}: {facts['lines']} lines")
    for vintage, facts in expected["vintages"].items():
        print(f"{vintage}: {facts['distinct_loans']} loans, {facts['clean_loans']} clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
