"""Read stored tables in tests: the examples of expected.json, and the content of a table without its run columns."""

from decimal import Decimal
from functools import cache
from typing import Any

from crp.common.context import Context

# These columns say when and by which run a row was written. Everything else must be the same in every run.
RUN_COLUMNS = ("run_id", "loaded_at", "recorded_at")


def content(ctx: Context, table: str) -> list[str]:
    """Return the rows of a table as sorted texts, without the columns that differ between runs."""
    rows = ctx.tables.read(table).drop(*RUN_COLUMNS)
    return sorted(repr(row) for row in rows.select(*sorted(rows.columns)).collect())


def wrong_examples(ctx: Context, examples: list[dict[str, Any]]) -> list[str]:
    """Compare stored rows with examples of expected.json and return one text per difference."""

    @cache
    def rows(table: str) -> list[dict[str, Any]]:
        return [row.asDict() for row in ctx.tables.read(table).collect()]

    loan_keys = {row["loan_id"]: row["loan_key"] for row in rows("gold.dim_loan")}
    wrong = []
    for example in examples:
        table, where = example["table"], dict(example["where"])
        if table.startswith("gold.fact") and "loan_id" in where:
            where["loan_key"] = loan_keys[where.pop("loan_id")]
        found = [row for row in rows(table) if all(_same(row[name], value) for name, value in where.items())]
        if len(found) != 1:
            wrong.append(f"{table} {example['where']}: {len(found)} rows")
            continue
        for name, value in example["expect"].items():
            if not _same(found[0][name], value):
                wrong.append(f"{table} {example['where']}: {name} is {found[0][name]}, expected {value}")
    return wrong


def _same(stored: object, expected: object) -> bool:
    if isinstance(stored, Decimal | int) and not isinstance(stored, bool) and expected is not None:
        return stored == Decimal(expected)
    return (stored.isoformat() if hasattr(stored, "isoformat") else stored) == expected
