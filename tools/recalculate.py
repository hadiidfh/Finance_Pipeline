"""Independent recalculation of one delinquency month (acceptance criterion AC-01).

This program reads the raw performance file and calculates the eight measures of
`agg_delinquency_month` for one month. It uses only the Python standard library and
shares no code with the pipeline. Only the comparison with an export needs pyarrow.

    python tools/recalculate.py --perf PATH --vintage 2007 --month 201206 --export FOLDER

PATH is a plain file, `outer.zip!member` or `outer.zip!inner.zip!member`.

The result is private, because a count can be below 10 loans. No message contains a
source line or a loan ID.

Exit codes: 0 = finished (and every measure matches), 1 = a measure does not match,
2 = the month cannot be calculated or compared.
"""

import argparse
import contextlib
import datetime
import io
import json
import re
import sys
import zipfile
import zlib
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

PERF_FIELD_COUNT = 35
LOAN_ID, REPORT_MONTH, CURRENT_UPB, STATUS_CODE, EXIT_CODE = 0, 1, 2, 3, 8
NUMBER = re.compile(rb"[+-]?(\d+(\.\d*)?|\.\d+)")
CENT = Decimal("0.01")
MILLIONTH = Decimal("0.000001")


class CannotCalculate(Exception):
    """The input does not allow a fair comparison. The message holds counts only."""


# control_totals.py has the same function. Each tool stays one file that runs alone.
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


def rows_of_month(lines, month):
    """Return (loan ID, balance, status, exit code) for each row of the month."""
    wanted = month.encode("ascii")
    rows = []
    wrong_field_count = 0
    for line in lines:
        fields = line.rstrip(b"\r\n").split(b"|")
        if len(fields) != PERF_FIELD_COUNT:
            wrong_field_count += 1
        elif fields[REPORT_MONTH] == wanted:
            rows.append((fields[LOAN_ID], fields[CURRENT_UPB], fields[STATUS_CODE], fields[EXIT_CODE]))
    if wrong_field_count:
        raise CannotCalculate(
            f"{wrong_field_count} lines do not have {PERF_FIELD_COUNT} fields. The pipeline rejects such a file."
        )
    return rows


def check_rows(rows, month):
    """Stop where the pipeline would quarantine rows, because the numbers would differ."""
    if not rows:
        raise CannotCalculate(f"The file has no rows for month {month}.")
    missing = sum(not loan_id for loan_id, *_ in rows)
    if missing:
        raise CannotCalculate(f"{missing} rows of month {month} have no loan ID.")
    repeated = len(rows) - len({loan_id for loan_id, *_ in rows})
    if repeated:
        raise CannotCalculate(
            f"{repeated} rows of month {month} repeat a loan. "
            "The comparison would not be fair, because the pipeline quarantines duplicates."
        )
    unreadable = sum(bool(upb) and not NUMBER.fullmatch(upb) for _, upb, *_ in rows)
    if unreadable:
        raise CannotCalculate(f"{unreadable} rows of month {month} have an unreadable balance.")


def calculate(rows):
    """Calculate the eight measures. Only rows without an exit code are active."""
    active = xx = ra = 0
    balance = Decimal(0)
    # Key = the lowest status that counts: 0 is the denominator, 1 is 30+, 3 is 90+.
    loans = dict.fromkeys((0, 1, 3), 0)
    balances = dict.fromkeys((0, 1, 3), Decimal(0))

    for _, upb_text, status, exit_code in rows:
        if exit_code:
            continue
        # An empty balance adds nothing to a sum, but the loan still counts.
        upb = Decimal(upb_text.decode("ascii")) if upb_text else Decimal(0)
        active += 1
        balance += upb
        xx += status == b"XX"
        ra += status == b"RA"
        if len(status) == 2 and status.isdigit():
            for limit in loans:
                if int(status) >= limit:
                    loans[limit] += 1
                    balances[limit] += upb

    return {
        "active_loans": measure("count", active, 1, active),
        "active_balance": measure("total", balance, 1, active),
        "loans_xx": measure("count", xx, 1, xx),
        "loans_ra": measure("count", ra, 1, ra),
        "rate_30_plus_loans": measure("rate", loans[1], loans[0], loans[0]),
        "rate_90_plus_loans": measure("rate", loans[3], loans[0], loans[0]),
        "rate_30_plus_balance": measure("rate", balances[1], balances[0], loans[0]),
        "rate_90_plus_balance": measure("rate", balances[3], balances[0], loans[0]),
    }


def measure(measure_type, numerator, denominator, loans_behind):
    numerator = Decimal(numerator).quantize(CENT, rounding=ROUND_HALF_UP)
    denominator = Decimal(denominator).quantize(CENT, rounding=ROUND_HALF_UP)
    value = None
    if denominator:
        with localcontext(prec=60):
            value = (numerator / denominator).quantize(MILLIONTH, rounding=ROUND_HALF_UP)
    return {
        "measure_type": measure_type,
        "numerator": numerator,
        "denominator": denominator,
        "loans_behind": loans_behind,
        "value": value,
    }


def compare_with_export(measures, folder, vintage, month):
    """Print match or no match per measure. Return True if everything matches."""
    import pyarrow
    import pyarrow.parquet

    path = Path(folder) / "agg_delinquency_month.parquet"
    month_key = datetime.date(int(month[:4]), int(month[4:]), 1)
    columns = ["measure", "measure_type", "numerator", "denominator", "loans_behind", "value"]
    try:
        exported = pyarrow.parquet.read_table(
            path,
            columns=columns,
            filters=[("vintage", "=", vintage), ("month_key", "=", month_key)],
        ).to_pylist()
    except (OSError, pyarrow.ArrowException) as error:
        raise CannotCalculate(f"Cannot read the export: {error}") from error

    all_match = True
    for name in sorted(measures.keys() | {row["measure"] for row in exported}):
        found = [row for row in exported if row["measure"] == name]
        expected = [{"measure": name, **measures[name]}] if name in measures else []
        match = found == expected
        all_match = all_match and match
        print(f"{name}: {'match' if match else 'no match'}")
    return all_match


def year_month(text):
    if not re.fullmatch(r"[1-9]\d{3}(0[1-9]|1[0-2])", text, flags=re.ASCII):
        raise argparse.ArgumentTypeError("use YYYYMM, for example 201206")
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description="Recalculate one delinquency month.")
    parser.add_argument("--perf", required=True, help="performance file of one vintage")
    parser.add_argument("--vintage", required=True, type=int)
    parser.add_argument("--month", required=True, type=year_month, help="YYYYMM")
    parser.add_argument("--out", help="JSON file for the result (keep it private)")
    parser.add_argument("--export", help="folder that holds agg_delinquency_month.parquet")
    args = parser.parse_args(argv)

    try:
        with open_source(args.perf) as lines:
            rows = rows_of_month(lines, args.month)
        check_rows(rows, args.month)
        measures = calculate(rows)

        result = {"vintage": args.vintage, "month": args.month, "measures": measures}
        text = json.dumps(result, indent=2, sort_keys=True, default=str) + "\n"
        if args.out:
            with Path(args.out).open("w", encoding="utf-8", newline="\n") as file:
                file.write(text)
        elif not args.export:
            print(text, end="")

        if args.export and not compare_with_export(measures, args.export, args.vintage, args.month):
            return 1
    except CannotCalculate as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 2
    except (OSError, EOFError, KeyError, zipfile.BadZipFile, zlib.error) as error:
        print(f"Cannot read or write a file: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
