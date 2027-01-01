"""Independent control totals for the Freddie Mac loan files.

This program calculates the numbers a second time, so that the pipeline can be
compared with them. It uses only the Python standard library and shares no code
with the pipeline. Keep it that way: a shared mistake would stay hidden.

    python tools/control_totals.py --orig PATH --perf PATH --vintage 2007 --out totals.json

PATH is a plain file, `outer.zip!member` or `outer.zip!inner.zip!member`.

The totals are private, because some can come from fewer than 10 loans. No
message contains a source line or a loan ID.

Exit codes: 0 = finished (and every check matches), 1 = a check does not match,
2 = the input cannot be read.
"""

import argparse
import contextlib
import io
import json
import re
import sys
import zipfile
import zlib
from array import array
from collections import Counter, defaultdict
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

PLACEHOLDERS = {
    "fico": b"9999",
    "mi_pct": b"999",
    "cltv": b"999",
    "dti": b"999",
    "ltv": b"999",
    "units": b"99",
    "property_type": b"99",
    "num_borrowers": b"99",
    "first_time_homebuyer": b"9",
    "occupancy": b"9",
    "channel": b"9",
    "loan_purpose": b"9",
    "postal_code": b"000",
}
CREDIT_EXITS = {b"02", b"03", b"09"}
MAX_RATE = Decimal(12)

# Statuses as small numbers. 0 to 99 are the two-digit statuses.
STATUS_XX, STATUS_RA, STATUS_OTHER, STATUS_CONFLICT = 100, 101, 102, 103

# Each performance row is packed into one 64-bit number: loan | month | status.
# 19.5 million rows then need about 160 MB, and sorting the numbers puts the rows
# of each loan in month order.
STATUS_BITS = 8
MONTH_BITS = 17
LOANS_PER_BLOCK = 8192

NUMBER = re.compile(rb"[+-]?(\d+(\.\d*)?|\.\d+)")
YEAR_MONTH = re.compile(rb"\d{4}(0[1-9]|1[0-2])")


@contextlib.contextmanager
def open_source(path):
    """Open a file, also inside nested zip files, without unpacking it to disk."""
    first, *members = re.split(r"(?<=\.zip)!", path, flags=re.IGNORECASE)
    with contextlib.ExitStack() as stack:
        stream = stack.enter_context(Path(first).open("rb"))
        for member in members:
            archive = stack.enter_context(zipfile.ZipFile(stream))
            stream = stack.enter_context(archive.open(member))
        yield io.BufferedReader(stream, 1 << 20)


def to_decimal(text):
    """Return the exact number, or None if the text is not a plain number."""
    return Decimal(text.decode("ascii")) if NUMBER.fullmatch(text) else None


def money(amount):
    return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def classify_rate(text):
    """Return 'empty', 'unreadable', 'invalid' or 'valid'."""
    if not text:
        return "empty"
    rate = to_decimal(text)
    if rate is None:
        return "unreadable"
    return "valid" if 0 < rate <= MAX_RATE else "invalid"


def encode_status(text):
    if len(text) == 2 and text.isdigit():
        return int(text)
    return {b"XX": STATUS_XX, b"RA": STATUS_RA}.get(text, STATUS_OTHER)


def encode_month(text):
    """Return the number of months since year 0, or None if this is not a YYYYMM month."""
    if not YEAR_MONTH.fullmatch(text):
        return None
    return int(text[:4]) * 12 + int(text[4:]) - 1


def decode_month(number):
    return f"{number // 12:04d}{number % 12 + 1:02d}"


def count_origination(lines):
    column = {name: position for position, name in enumerate(ORIG_COLUMNS)}
    placeholders = [(name, column[name], code) for name, code in PLACEHOLDERS.items()]
    placeholder_counts = dict.fromkeys(PLACEHOLDERS, 0)
    field_counts, dti_999, rates, vantage = Counter(), Counter(), Counter(), Counter()
    loans = set()
    missing_loan_id = 0

    for line in lines:
        fields = line.rstrip(b"\r\n").split(b"|")
        field_counts[len(fields)] += 1
        if len(fields) != len(ORIG_COLUMNS):
            continue
        if fields[column["loan_id"]]:
            loans.add(fields[column["loan_id"]])
        else:
            missing_loan_id += 1
        for name, position, code in placeholders:
            if fields[position] == code:
                placeholder_counts[name] += 1
        if fields[column["dti"]] == PLACEHOLDERS["dti"]:
            dti_999["harp" if fields[column["harp_indicator"]] == b"Y" else "other"] += 1
        rates[classify_rate(fields[column["orig_rate"]])] += 1
        score = fields[column["vantage_score"]]
        vantage["9999" if score == b"9999" else "other" if score else "empty"] += 1

    return {
        "lines": field_counts.total(),
        "lines_by_field_count": by_text_key(field_counts),
        "lines_missing_loan_id": missing_loan_id,
        "distinct_loans": len(loans),
        "placeholders": placeholder_counts,
        "dti_999_harp_y": dti_999["harp"],
        "dti_999_not_harp_y": dti_999["other"],
        "rate_invalid": rates["invalid"],
        "rate_unreadable": rates["unreadable"],
        "vantage_score_9999": vantage["9999"],
        "vantage_score_empty": vantage["empty"],
        "vantage_score_other": vantage["other"],
    }


def count_performance(lines):
    width = len(PERF_COLUMNS)
    exit_at, rate_at, loss_at, eltv_at, plan_at = (
        PERF_COLUMNS.index(name) for name in ("exit_code", "current_rate", "actual_loss", "eltv", "assistance_plan")
    )
    field_counts, exits, special_status, rates = Counter(), Counter(), Counter(), Counter()
    loss_by_exit = defaultdict(Decimal)
    loans_by_exit = defaultdict(set)
    ended_loans, brl_01_loans = set(), set()
    loan_numbers, months, statuses, rate_classes = {}, {}, {}, {}
    blocks = []
    good_lines = missing_loan_id = invalid_month = 0
    loss_rows = loss_unreadable = upb_zero_active = plan_f = eltv_999 = 0
    loan_id = loan = append = None

    for line in lines:
        fields = line.rstrip(b"\r\n").split(b"|")
        if len(fields) != width:
            field_counts[len(fields)] += 1
            continue
        good_lines += 1

        if fields[0] != loan_id:
            loan_id = fields[0]
            loan = loan_numbers.setdefault(loan_id, len(loan_numbers)) if loan_id else None
            if loan is not None:
                if loan // LOANS_PER_BLOCK == len(blocks):
                    blocks.append(array("Q"))
                append = blocks[loan // LOANS_PER_BLOCK].append

        text = fields[3]
        status = statuses.get(text)
        if status is None:
            status = statuses[text] = encode_status(text)
        if status > 99:
            special_status[status] += 1

        text = fields[1]
        month = months.get(text)
        if month is None:
            month = encode_month(text)
            if month is not None:
                months[text] = month

        if month is None:
            invalid_month += 1
        elif loan is not None:
            append((loan << MONTH_BITS | month) << STATUS_BITS | status)
        if loan is None:
            missing_loan_id += 1

        exit_code = fields[exit_at]
        if exit_code:
            exits[exit_code] += 1
            if loan is not None:
                loans_by_exit[exit_code].add(loan)
                ended_loans.add(loan)
        # Nearly all balances start with 1 to 9, so only the rest needs the slow conversion.
        elif fields[2][:1] not in b"123456789" and to_decimal(fields[2]) == 0:
            upb_zero_active += 1

        if (2 < status < 100 or exit_code in CREDIT_EXITS) and loan is not None:
            brl_01_loans.add(loan)

        text = fields[rate_at]
        rate_class = rate_classes.get(text)
        if rate_class is None:
            rate_class = rate_classes[text] = classify_rate(text)
        if rate_class != "valid":
            rates[rate_class] += 1

        text = fields[loss_at]
        if text:
            loss_rows += 1
            loss = to_decimal(text)
            if loss is None:
                loss_unreadable += 1
            else:
                loss_by_exit[exit_code] += loss

        if fields[plan_at] == b"F":
            plan_f += 1
        if fields[eltv_at] == b"999":
            eltv_999 += 1

    if good_lines:
        field_counts[width] = good_lines
    return {
        "lines": field_counts.total(),
        "lines_by_field_count": by_text_key(field_counts),
        "lines_missing_loan_id": missing_loan_id,
        "lines_invalid_report_month": invalid_month,
        "distinct_loans": len(loan_numbers),
        "first_report_month": decode_month(min(months.values())) if months else None,
        "last_report_month": decode_month(max(months.values())) if months else None,
        "actual_loss_rows": loss_rows,
        "actual_loss_unreadable": loss_unreadable,
        "actual_loss_by_exit_code": {exit_name(code): money(total) for code, total in loss_by_exit.items()},
        "loans_by_exit_code": {
            **{exit_name(code): len(loans) for code, loans in loans_by_exit.items()},
            "none": len(loan_numbers) - len(ended_loans),
        },
        "upb_zero_active": upb_zero_active,
        "rate_invalid": rates["invalid"],
        "rate_unreadable": rates["unreadable"],
        "plan_f_rows": plan_f,
        "eltv_999": eltv_999,
        "status_xx_rows": special_status[STATUS_XX],
        "status_ra_rows": special_status[STATUS_RA],
        "status_not_listed_rows": special_status[STATUS_OTHER],
        "loans_meeting_brl_01": len(brl_01_loans),
        **count_steps(blocks),
    }


def count_steps(blocks):
    """Compare neighbouring months of each loan. The order of the file does not matter."""
    steps = jumps = gaps = duplicates = 0
    month_mask = (1 << MONTH_BITS) - 1
    status_mask = (1 << STATUS_BITS) - 1

    for block in blocks:
        rows = sorted(block)
        records = one_record_per_month(rows)
        duplicates += len(rows) - len(records)
        previous_month, previous_status = -2, STATUS_OTHER
        for record in records:
            # loan_month still holds the loan number. No month uses the highest value of its
            # bits, so a difference of 1 always means two months of the same loan.
            loan_month = record >> STATUS_BITS
            status = record & status_mask
            if loan_month - previous_month == 1:
                if status < 100 and previous_status < 100:
                    steps += 1
                    if status > previous_status + 1:
                        jumps += 1
            elif loan_month | month_mask == previous_month | month_mask:
                gaps += 1
            previous_month, previous_status = loan_month, status

    return {
        "status_steps_compared": steps,
        "status_jump": jumps,
        "month_gap": gaps,
        "duplicate_loan_month_rows": duplicates,
    }


def one_record_per_month(rows):
    """Keep one record per loan and month.

    If the rows of one month disagree about the status, nobody can say which is right. The
    month then still counts as present, but its status is not compared.
    """
    if len({row >> STATUS_BITS for row in rows}) == len(rows):
        return rows
    status_of = {}
    for row in rows:
        loan_month, status = row >> STATUS_BITS, row & ((1 << STATUS_BITS) - 1)
        known = status_of.setdefault(loan_month, status)
        if known != status:
            status_of[loan_month] = STATUS_CONFLICT
    return [loan_month << STATUS_BITS | status for loan_month, status in status_of.items()]


def exit_name(code):
    return code.decode("ascii", "replace") or "none"


def by_text_key(counts):
    return {str(key): count for key, count in counts.items()}


# Known answers for the full 2007Q1 files: section 5.3 of the build specification.
PILOT_2007Q1 = {
    "Origination rows = distinct loans": (
        lambda o, p: (o["lines"], o["distinct_loans"]),
        (302_331, 302_331),
    ),
    "Performance rows": (lambda o, p: p["lines"], 19_455_523),
    "Rows with an Actual Loss": (lambda o, p: p["actual_loss_rows"], 24_436),
    "Status steps compared": (lambda o, p: p["status_steps_compared"], 19_033_453),
    "STATUS_JUMP": (lambda o, p: p["status_jump"], 7_049),
    "MONTH_GAP": (lambda o, p: p["month_gap"], 199),
    "UPB_ZERO_ACTIVE": (lambda o, p: p["upb_zero_active"], 3),
    "RATE_INVALID (performance)": (lambda o, p: p["rate_invalid"], 29),
    "Rows with plan F": (lambda o, p: p["plan_f_rows"], 26_301),
    "Loans meeting BRL-01": (lambda o, p: p["loans_meeting_brl_01"], 47_461),
}
CHECKS = {"pilot-2007Q1": PILOT_2007Q1}


def run_checks(name, totals):
    """Print match or no match per check. Numbers stay in the private output file."""
    all_match = True
    for title, (actual, expected) in CHECKS[name].items():
        match = actual(totals["origination"], totals["performance"]) == expected
        all_match = all_match and match
        print(f"{title}: {'match' if match else 'no match'}")
    return all_match


def main(argv=None):
    parser = argparse.ArgumentParser(description="Independent control totals for the loan files.")
    parser.add_argument("--orig", help="origination file")
    parser.add_argument("--perf", help="performance file")
    parser.add_argument("--vintage", type=int, help="label written to the output")
    parser.add_argument("--out", help="JSON file for the totals (keep it private)")
    parser.add_argument("--check", choices=CHECKS, help="compare with known answers")
    args = parser.parse_args(argv)
    if not (args.orig or args.perf):
        parser.error("give --orig, --perf or both")
    if args.check and not (args.orig and args.perf):
        parser.error("--check needs both --orig and --perf")

    totals = {"vintage": args.vintage}
    for section, path, count in (
        ("origination", args.orig, count_origination),
        ("performance", args.perf, count_performance),
    ):
        if not path:
            continue
        try:
            with open_source(path) as lines:
                totals[section] = count(lines)
        except (OSError, EOFError, KeyError, zipfile.BadZipFile, zlib.error) as error:
            print(f"Cannot read the {section} file: {error}", file=sys.stderr)
            return 2

    text = json.dumps(totals, indent=2, sort_keys=True) + "\n"
    if args.out:
        with Path(args.out).open("w", encoding="utf-8", newline="\n") as file:
            file.write(text)
    elif not args.check:
        print(text, end="")

    if args.check and not run_checks(args.check, totals):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
