"""Made-up source lines for tests of single rules: a clean line, with some fields changed."""

from collections.abc import Iterable

from pyspark.sql import DataFrame, SparkSession

from crp.common.layout import load_layout

BRONZE_COLUMNS = """
    record_key string, raw_line string, source_file string, line_no bigint, release string, vintage int, run_id string,
    loaded_at timestamp"""

_CLEAN = {
    "origination": {
        "fico": 720,
        "first_payment_date": 200703,
        "first_time_homebuyer": "N",
        "maturity_date": 203702,
        "msa": 12345,
        "mi_pct": 0,
        "units": 1,
        "occupancy": "P",
        "cltv": 75,
        "dti": 30,
        "orig_upb": 200000,
        "ltv": 75,
        "orig_rate": "6.000",
        "channel": "R",
        "state": "CA",
        "property_type": "SF",
        "postal_code": "90000",
        "loan_purpose": "P",
        "orig_term": 360,
        "num_borrowers": 2,
        "seller_name": "SELLER A",
        "vantage_score": 9999,
    },
    "performance": {
        "current_upb": 200000,
        "status_code": "00",
        "current_rate": "6.000",
        "interest_bearing_upb": 200000,
        "non_interest_upb": 0,
        "eltv": 999,
        "servicer_name": "SERVICER A",
    },
}


def loan_id(number: int, year: int = 7, quarter: int = 1) -> str:
    """Return an ID that can never belong to a real loan: its sequence number starts at 9900000."""
    return f"F{year:02d}Q{quarter}{9_900_000 + number}"


def source_line(kind: str, **fields: object) -> str:
    values = _CLEAN[kind] | fields
    unknown = set(values) - {column.name for column in load_layout()[kind]}
    assert not unknown, f"no such columns: {unknown}"
    return "|".join(str(values.get(column.name, "")) for column in load_layout()[kind])


def bronze_rows(spark: SparkSession, kind: str, lines: Iterable[tuple[int, str]]) -> DataFrame:
    """Return rows as they are in Bronze for (vintage, line)."""
    rows = [
        (f"48|{vintage}|{kind}|{number}", line, f"{kind}.txt", number, "48", vintage, "test", None)
        for number, (vintage, line) in enumerate(lines, start=1)
    ]
    return spark.createDataFrame(rows, BRONZE_COLUMNS)
