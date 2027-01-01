"""build-public: the public version of the measures, and the proof that it hides every small value (CMP-07, BRL-18)."""

from collections import Counter
from collections.abc import Iterable

from pyspark.sql import Column
from pyspark.sql import functions as F
from pyspark.sql.types import StructType

from crp.checks.check import BLOCK, INFO, Check, finish_checks
from crp.common.context import Context, TaskResult
from crp.export.agg_rows import AggRow, RowId
from crp.export.hidden_values import choose_hidden, without_early_months
from crp.export.public_proof import prove_public
from crp.gold.grains import MEASURES
from crp.gold.sql_files import make_views, select_from_file

_RULE = "BRL-18, AC-36"
_NAMED_FINDINGS = 5
_RESULTS = ("numerator", "denominator", "loans_behind", "value")
# These columns tell something about the loans behind a hidden value, so a hidden row loses them too.
_EMPTY_WHEN_HIDDEN = {"low_observations", "loans_below_age", "late_entry_loans", "unresolved_defaults"}


def run(ctx: Context) -> TaskResult:
    """Write the seven pub_ tables, read them back and prove them. A finding stops the run before the export."""
    private = _read_measures(ctx, "agg")
    limit = ctx.settings.limits.public_min_loans
    shared = without_early_months(private, limit)
    hidden = choose_hidden(shared, limit)
    for table in MEASURES:
        _write_public_table(ctx, table, shared, hidden)

    checked = Counter(row.table for row in shared)
    hidden_rows = Counter(row_id.table for row_id in hidden)
    counts = [
        Check(
            "public_hidden_rows",
            _RULE,
            INFO,
            passed=True,
            detail=f"{hidden_rows[table]} of {checked[table]} rows are hidden",
            table_name=_stored(public_name(table)),
            failed=hidden_rows[table],
            checked=checked[table],
            kind="count",
        )
        for table in MEASURES
    ]
    findings = find_leaks(ctx)
    proof = Check(
        "dq_public_values",
        _RULE,
        BLOCK,
        passed=not findings,
        detail=describe(findings),
        failed=len(findings),
        checked=len(private),
    )
    finish_checks(ctx, "public", [*counts, proof])
    return TaskResult(rows_in=len(private), rows_out=len(shared))


def find_leaks(ctx: Context) -> list[str]:
    """Compare the stored public tables with the private ones. Return one text per problem, without hidden values."""
    findings = prove_public(
        _read_measures(ctx, "agg"), _read_measures(ctx, "pub"), ctx.settings.limits.public_min_loans
    )
    return [*findings, *(finding for table in MEASURES for finding in _wrong_columns(ctx, table))]


def describe(findings: list[str]) -> str:
    if not findings:
        return "no hidden value can be worked out from the public version"
    more = f"; and {len(findings) - _NAMED_FINDINGS} more" if len(findings) > _NAMED_FINDINGS else ""
    return f"{len(findings)} problems: {'; '.join(findings[:_NAMED_FINDINGS])}{more}"


def public_name(table: str) -> str:
    return table.replace("agg_", "pub_", 1)


def _stored(table: str) -> str:
    return f"gold.{table}"


def _read_measures(ctx: Context, version: str) -> list[AggRow]:
    """Return the rows of all measures. The rows of both versions carry the private name, to compare them."""
    rows = []
    for table, grain in MEASURES.items():
        stored = ctx.tables.read(_stored(table if version == "agg" else public_name(table)))
        flag = F.lit(False) if version == "agg" else F.col("is_hidden")
        for row in stored.select(*grain, "measure", "measure_type", *_RESULTS, flag).collect():
            rows.append(AggRow(table, tuple(row[: len(grain)]), *row[len(grain) :]))
    return rows


def _write_public_table(ctx: Context, table: str, shared: Iterable[AggRow], hidden: Iterable[RowId]) -> None:
    make_views(ctx, [_stored(table)])
    if "month_key" in MEASURES[table]:
        months = sorted({(row.grain[1],) for row in shared if row.table == table})
        ctx.spark.createDataFrame(months, "month_key date").createOrReplaceTempView("public_months")
    keys = [*MEASURES[table], "measure"]
    fields = ctx.tables.read(_stored(table)).schema
    rows = [(*row_id.grain, row_id.measure) for row_id in hidden if row_id.table == table]
    names = ctx.spark.createDataFrame(rows, StructType([fields[key] for key in keys]))
    names.createOrReplaceTempView("hidden_values")
    name = public_name(table)
    ctx.tables.replace(_stored(name), select_from_file(ctx, f"public/{name}"))


def _wrong_columns(ctx: Context, table: str) -> list[str]:
    """Check the columns that the proof does not know, for example the unresolved defaults beside the curve."""
    private, public = ctx.tables.read(_stored(table)), ctx.tables.read(_stored(public_name(table)))
    if set(public.columns) != {*private.columns, "is_hidden"}:
        different = sorted(set(public.columns) ^ {*private.columns, "is_hidden"})
        return [f"{public_name(table)}: columns missing or added: {', '.join(different)}"]
    keys = [*MEASURES[table], "measure"]
    others = [name for name in private.columns if name not in {*keys, "measure_type", *_RESULTS}]
    both = public.alias("public").join(private.alias("private"), keys)
    wrong = both.agg(*(F.count_if(_differs(name)).alias(name) for name in others)).first()
    return [f"{public_name(table)}: {wrong[name]} rows have a wrong {name}" for name in others if wrong[name]]


def _differs(name: str) -> Column:
    expected = F.col(f"private.{name}")
    if name in _EMPTY_WHEN_HIDDEN:
        expected = F.when(~F.col("public.is_hidden"), expected)
    return ~F.col(f"public.{name}").eqNullSafe(expected)
