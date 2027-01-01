"""check-silver: nothing is lost or changed between Bronze and Silver (CMP-06, Technical Design §6.10 and §6.11).

The source side of every comparison is read again from the lines in Bronze, without the code that builds Silver.
"""

from collections import Counter
from collections.abc import Mapping
from decimal import Decimal
from pathlib import PurePosixPath

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from crp.bronze.loan_tables import raw_field, read_loan_lines
from crp.checks.check import BLOCK, Check, run_checks
from crp.checks.economic import economic_checks
from crp.checks.gates import mark_silver
from crp.checks.reconcile import Comparison, compare
from crp.checks.silver_counts import SILVER_COUNTS
from crp.common.context import Context, TaskResult
from crp.common.layout import KINDS, load_layout
from crp.common.storage import raw_loan_path
from crp.silver.build_silver import LOAN_TABLES, ORIGINATION, PERFORMANCE
from crp.silver.quarantine import QUARANTINE
from crp.silver.rules import find_rule

# More decimals than a cent, so that a rounded amount would show up as a difference.
_EXACT = "decimal(20,4)"
_NO_CODE = "no exit code"


def run(ctx: Context) -> TaskResult:
    run_checks(ctx, "silver", SILVER_CHECKS)
    mark_silver(ctx, passed=True)
    return TaskResult()


def record_coverage(ctx: Context) -> list[Check]:
    """Rows in Bronze = rows in Silver + quarantined records (CTL-02)."""
    comparisons = []
    for kind, table in LOAN_TABLES.items():
        bronze = _rows_per_vintage(read_loan_lines(ctx, kind))
        accounted = _rows_per_vintage(ctx.tables.read(table, ctx.vintages))
        accounted.update(_rows_per_vintage(quarantined_records(ctx, kind)))
        comparisons += [
            Comparison(
                "CTL-02",
                "records",
                vintage,
                table,
                "rows in Bronze",
                bronze[vintage],
                "rows in Silver + quarantined records",
                accounted[vintage],
            )
            for vintage in ctx.vintages
        ]
    return [compare(ctx, "record_coverage", "CTL-02, FR-09", comparisons)]


def quarantine_rules(ctx: Context) -> list[Check]:
    """No row of Silver breaks a rule of the quarantine. With CTL-02, all rows that break one are then quarantined."""
    loans = ctx.tables.read(ORIGINATION, ctx.vintages)
    months = ctx.tables.read(PERFORMANCE, ctx.vintages)
    rows = {ORIGINATION: loans.count(), PERFORMANCE: months.count()}
    broken = {
        ("dq_key_present", "SCH-02", ORIGINATION): loans.where("loan_id IS NULL").count(),
        ("dq_key_present", "SCH-02", PERFORMANCE): months.where("loan_id IS NULL OR report_month IS NULL").count(),
        ("dq_unique_records", "SCH-04", ORIGINATION): rows[ORIGINATION] - _distinct(loans, "loan_id"),
        ("dq_unique_records", "SCH-04", PERFORMANCE): rows[PERFORMANCE] - _distinct(months, "loan_id", "report_month"),
        ("dq_has_origination", "BUS-02", PERFORMANCE): (
            months.join(loans.select("vintage", "loan_id"), ["vintage", "loan_id"], "left_anti").count()
        ),
    }
    quarantined = Counter()
    for kind, table in LOAN_TABLES.items():
        for row in quarantined_records(ctx, kind, "rule_id").groupBy("rule_id").count().collect():
            quarantined[row["rule_id"], table] = row["count"]
    results = []
    for (name, rule_id, table), left in broken.items():
        records = quarantined[rule_id, table]
        detail = f"{records} records are in the quarantine because of this rule, {left} rows of {table} still break it"
        rule = f"{rule_id}, T-15"
        results.append(Check(name, rule, BLOCK, left == 0, detail, table, failed=left, checked=rows[table]))
    return results


def loss_integrity(ctx: Context) -> list[Check]:
    """Actual Loss per exit code: source lines = Silver + quarantine, to the cent (CTL-03)."""
    code, loss = raw_field("performance", "exit_code"), raw_field("performance", "actual_loss").try_cast(_EXACT)
    source = _loss_per_code(read_loan_lines(ctx, "performance"), code, loss)
    quarantined = _loss_per_code(quarantined_records(ctx, "performance"), code, loss)
    silver_rows = ctx.tables.read(PERFORMANCE, ctx.vintages)
    silver = _loss_per_code(silver_rows, F.col("exit_code"), F.col("actual_loss"))
    listed = {(vintage, code) for vintage in ctx.vintages for code in find_rule("LOSS_WRONG_CODE").limit["loss_codes"]}
    comparisons = [
        Comparison(
            "CTL-03",
            "Actual Loss",
            vintage,
            f"exit code {code}",
            "source lines in Bronze",
            source.get((vintage, code), Decimal(0)),
            "Silver + quarantine",
            silver.get((vintage, code), Decimal(0)) + quarantined.get((vintage, code), Decimal(0)),
        )
        for vintage, code in sorted(listed | source.keys() | silver.keys())
    ]
    return [compare(ctx, "loss_integrity", "CTL-03, FR-05", comparisons)]


def missing_codes(ctx: Context) -> list[Check]:
    """Every published code for "not available" became an empty value with a reason (AC-13)."""
    comparisons = []
    for kind in KINDS:
        columns = [column for column in load_layout()[kind] if column.missing_code and not column.leave_out]
        codes = {column.silver_name: raw_field(kind, column.name) == column.missing_code for column in columns}
        reasons = {
            name: F.col(name).isNull() & F.col(f"{name}_missing_reason").isin("not_available", "not_applicable_harp")
            for name in codes
        }
        comparisons += _compare_counts(ctx, kind, "AC-13", "codes for not available", codes, reasons)
    return [compare(ctx, "missing_codes", "AC-13, FR-03", comparisons)]


def forbearance_records(ctx: Context) -> list[Check]:
    """Rows with assistance plan F: source lines = Silver + quarantine (AC-24)."""
    source = {"assistance_plan": raw_field("performance", "assistance_plan") == "F"}
    silver = {"assistance_plan": F.col("assistance_plan") == "F"}
    comparisons = _compare_counts(ctx, "performance", "AC-24", "rows with plan F", source, silver)
    return [compare(ctx, "forbearance_records", "AC-24, FR-11", comparisons)]


def unused_columns(ctx: Context) -> list[Check]:
    """A column that Silver leaves out holds only its code for "not available" (T-14)."""
    results = []
    for column in load_layout()["origination"]:
        if column.leave_out:
            text = raw_field("origination", column.name)
            lines = read_loan_lines(ctx, "origination")
            rows, used = lines.agg(F.count("*"), F.count_if(text != column.missing_code)).first()
            detail = f"{used} of {rows} loans have a value in {column.name}, a column that Silver leaves out"
            name = f"{column.name}_unused"
            results.append(Check(name, "T-14", BLOCK, used == 0, detail, ORIGINATION, failed=used, checked=rows))
    return results


def quarantined_records(ctx: Context, kind: str, *more_keys: str) -> DataFrame:
    """Return every quarantined record of one file kind once, although it can break several rules."""
    names = [PurePosixPath(raw_loan_path(ctx.settings, kind, vintage)).name for vintage in ctx.vintages]
    rows = ctx.tables.read(QUARANTINE, ctx.vintages).where(F.col("source_file").isin(names))
    return rows.dropDuplicates(["record_key", *more_keys])


def _compare_counts(
    ctx: Context, kind: str, control: str, name: str, source: Mapping[str, Column], silver: Mapping[str, Column]
) -> list[Comparison]:
    """Compare how many rows meet each condition, per vintage. `source` reads raw_line, `silver` the typed columns."""
    in_bronze = _count_per_vintage(read_loan_lines(ctx, kind), source)
    in_quarantine = _count_per_vintage(quarantined_records(ctx, kind), source)
    in_silver = _count_per_vintage(ctx.tables.read(LOAN_TABLES[kind], ctx.vintages), silver)
    return [
        Comparison(
            control,
            name,
            vintage,
            column,
            "source lines in Bronze",
            in_bronze[vintage, column],
            "Silver + quarantine",
            in_silver[vintage, column] + in_quarantine[vintage, column],
        )
        for vintage in ctx.vintages
        for column in source
    ]


def _count_per_vintage(rows: DataFrame, conditions: Mapping[str, Column]) -> Counter:
    counts = rows.groupBy("vintage").agg(*(F.count_if(condition).alias(name) for name, condition in conditions.items()))
    return Counter({(row["vintage"], name): row[name] for row in counts.collect() for name in conditions})


def _rows_per_vintage(rows: DataFrame) -> Counter:
    return Counter(dict(rows.groupBy("vintage").count().collect()))


def _loss_per_code(rows: DataFrame, code: Column, loss: Column) -> dict[tuple[int, str], Decimal]:
    code = F.coalesce(code, F.lit(_NO_CODE))
    totals = rows.where(loss.isNotNull()).groupBy("vintage", code.alias("code")).agg(F.sum(loss).alias("loss"))
    return {(row["vintage"], row["code"]): row["loss"] for row in totals.collect()}


def _distinct(rows: DataFrame, *key: str) -> int:
    return rows.select(*key).distinct().count()


SILVER_CHECKS = (
    record_coverage,
    quarantine_rules,
    loss_integrity,
    missing_codes,
    forbearance_records,
    unused_columns,
    *SILVER_COUNTS,
    economic_checks,
)
