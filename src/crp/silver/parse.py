"""From the source line to typed columns: names (T-01), types (T-02) and codes for "not available" (T-03).

Spark 4 stops a job when a normal cast fails. Here the value becomes null instead and the name of its column goes into
a list, so that the quarantine can say what was wrong.
"""

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from crp.common.layout import Column as SourceColumn
from crp.common.layout import load_layout

ORIGIN = ("source_file", "line_no", "release", "vintage", "loaded_at", "run_id")
_NUMBERS = {"int": "int", "money": "decimal(14,2)", "rate": "decimal(6,3)"}


def typed_lines(lines: DataFrame, kind: str) -> DataFrame:
    """Return one row per Bronze row, with all columns of the layout under their Silver names."""
    columns = load_layout()[kind]
    fields = F.split("raw_line", r"\|", -1)
    kept = ("record_key", "raw_line", *ORIGIN)
    texts = lines.withColumn("fields", fields).select(
        *kept,
        F.size("fields").alias("field_count"),
        *(
            F.nullif(F.trim(F.get("fields", F.lit(position))), F.lit("")).alias(column.name)
            for position, column in enumerate(columns)
        ),
    )
    return texts.select(
        *kept,
        "field_count",
        _not_converted([column for column in columns if column.type in _NUMBERS]).alias("invalid_numbers"),
        _not_converted([column for column in columns if column.type == "month"]).alias("invalid_dates"),
        *(_convert(column).alias(column.silver_name) for column in columns),
    )


def without_codes(rows: DataFrame, kind: str) -> DataFrame:
    """Replace the published codes for "not available" by null and add a reason column for each of them (T-03)."""
    changes = {}
    for column in load_layout()[kind]:
        if column.missing_code and not column.leave_out:
            name = column.silver_name
            code = int(column.missing_code) if column.type == "int" else column.missing_code
            changes[f"{name}_missing_reason"] = F.when(F.col(name) == code, F.lit("not_available"))
            changes[name] = F.when(F.col(name) != code, F.col(name))
    return rows.withColumns(changes)


def checked_rate(name: str, highest: float) -> dict[str, Column]:
    """Return the published rate, the cleaned rate and the reason if it is impossible (T-11). It is not corrected."""
    published = F.col(name)
    possible = (published > 0) & (published <= highest)
    return {
        f"{name}_raw": published,
        name: F.when(possible, published),
        f"{name}_missing_reason": F.when(~possible, F.lit("out_of_range")),
    }


def months_from(start: str, end: str) -> Column:
    """Return the whole months between two columns that hold the first day of a month."""
    return F.months_between(end, start).cast("int")


def _convert(column: SourceColumn) -> Column:
    text = F.col(column.name)
    if column.type == "text":
        return text
    if column.type == "month":
        first_day = F.try_to_timestamp(F.concat(text, F.lit("01")), F.lit("yyyyMMdd"))
        return F.when(text.rlike(r"^\d{6}$"), F.to_date(first_day))
    return text.try_cast(_NUMBERS[column.type])


def _not_converted(columns: list[SourceColumn]) -> Column:
    """Return the names of the columns that hold a text but no value of their type."""
    failed = (
        F.when(F.col(column.name).isNotNull() & _convert(column).isNull(), F.lit(column.silver_name))
        for column in columns
    )
    return F.array_compact(F.array(*failed))
