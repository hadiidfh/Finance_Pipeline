"""check-gold: keys, totals, order and origin of the Gold tables (CMP-06, Technical Design §6.10 and §6.11).

Gold covers all vintages that were loaded, so these checks do too, also when the run selects one vintage.
"""

from crp.checks.check import BLOCK, WARN, Check, run_checks
from crp.checks.gold_totals import equal_totals
from crp.checks.reconcile import Comparison, compare
from crp.checks.records import RUN_INPUT
from crp.common.context import Context, TaskResult
from crp.gold.grains import DIMENSIONS, ECONOMY, LOAN_FACTS, MEASURES
from crp.gold.sql_files import make_views
from crp.silver.build_silver import ORIGINATION, PERFORMANCE
from crp.silver.economic_tables import UNEMPLOYMENT
from crp.silver.rules import find_rule

# Column -> the dimension that must have its value. Empty values are allowed only where a loan has not ended.
_REFERENCES = {
    "dim_loan.segment_key": "dim_segment.segment_key",
    "dim_loan.state_key": "dim_state.state_key",
    "fact_loan_month.loan_key": "dim_loan.loan_key",
    "fact_loan_month.month_key": "dim_month.month_key",
    "fact_loan_month.exit_code": "dim_exit_code.exit_code",
    "fact_exit.loan_key": "dim_loan.loan_key",
    "fact_exit.exit_code": "dim_exit_code.exit_code",
    "fact_exit.exit_month": "dim_month.month_key",
    "fact_loss.loan_key": "dim_loan.loan_key",
    "fact_loss.exit_code": "dim_exit_code.exit_code",
    "fact_loss.loss_month": "dim_month.month_key",
    "fact_default.loan_key": "dim_loan.loan_key",
    "fact_default.default_month": "dim_month.month_key",
    "agg_state_month.state_key": "dim_state.state_key",
}


def run(ctx: Context) -> TaskResult:
    vintages = [row["vintage"] for row in ctx.tables.read("gold.dim_loan").select("vintage").distinct().collect()]
    make_views(ctx, (ORIGINATION, PERFORMANCE), vintages)
    make_views(ctx, (UNEMPLOYMENT, *(f"gold.{name}" for name in (*DIMENSIONS, *LOAN_FACTS, *ECONOMY, *MEASURES))))
    run_checks(ctx, "gold", GOLD_CHECKS)
    return TaskResult()


def unique_rows(ctx: Context) -> list[Check]:
    """Every table has one row per key and no empty key. Two loans with the same loan_key would show up here (R8)."""
    keys = {**DIMENSIONS, **LOAN_FACTS, **ECONOMY, **{name: (*grain, "measure") for name, grain in MEASURES.items()}}
    query = " UNION ALL ".join(
        # COUNT(DISTINCT ...) leaves out a key with an empty part, so such a row counts as wrong.
        f"SELECT '{name}' AS name, COUNT(*) AS rows, COUNT(DISTINCT {', '.join(key)}) AS keys FROM {name}"
        for name, key in keys.items()
    )
    results = []
    for name, rows, distinct in ctx.spark.sql(query).collect():
        detail = f"{rows} rows, {distinct} different values of {', '.join(keys[name])}"
        check, rule = ("loan_key_unique", "R8") if name == "dim_loan" else ("unique_rows", "AC-14, AC-21")
        # A vintage can be without a loss or a default, but every other table has rows.
        passed = rows == distinct and (rows > 0 or name in ("fact_loss", "fact_default"))
        facts = {"table_name": f"gold.{name}", "failed": rows - distinct, "checked": rows}
        results.append(Check(check, rule, BLOCK, passed, detail, **facts))
    return results


def references(ctx: Context) -> list[Check]:
    """Every loan, month, state, segment and code of a table is in its dimension."""
    query = " UNION ALL ".join(
        f"SELECT '{column}' AS name, COUNT(*) AS missing "
        f"FROM {column.partition('.')[0]} LEFT ANTI JOIN {parent.partition('.')[0]} ON {column} = {parent} "
        f"WHERE {column} IS NOT NULL"
        for column, parent in _REFERENCES.items()
    )
    missing = {row["name"]: row["missing"] for row in ctx.spark.sql(query).collect() if row["missing"]}
    detail = f"{len(_REFERENCES) - len(missing)} of {len(_REFERENCES)} references are complete"
    if missing:
        places = (f"{column} ({rows} rows without {_REFERENCES[column]})" for column, rows in sorted(missing.items()))
        detail += f". Incomplete: {', '.join(places)}"
    facts = {"table_name": "gold", "failed": sum(missing.values())}
    return [Check("dq_references", "CTL-02, AC-18", BLOCK, not missing, detail, **facts)]


def order_of_measures(ctx: Context) -> list[Check]:
    """Find rows that no correct calculation can give (AC-16, AC-17)."""
    late = """
        SELECT {grain}, MAX(IF(measure = 'rate_90_plus_loans', numerator, NULL)) AS loans_90,
            MAX(IF(measure = 'rate_30_plus_loans', numerator, NULL)) AS loans_30,
            MAX(IF(measure = 'rate_30_plus_loans', denominator, NULL)) AS loans
        FROM {table} GROUP BY {grain}"""
    is_wrong = "NOT COALESCE(0 <= loans_90 AND loans_90 <= loans_30 AND loans_30 <= loans, FALSE)"
    curve = """
        SELECT vintage, segment_key, numerator, denominator,
            LAG(numerator) OVER (PARTITION BY vintage, segment_key ORDER BY loan_age) AS earlier,
            FIRST(denominator) OVER (PARTITION BY vintage, segment_key ORDER BY loan_age) AS first_denominator
        FROM agg_default_curve"""
    rules = (
        # name, rule, severity, table, rows to look at, condition of a wrong row, what is wrong
        *(
            (
                "delinquency_order",
                "AC-16",
                BLOCK,
                table,
                f"({late.format(table=table, grain=', '.join(MEASURES[table]))})",
                is_wrong,
                "are not in the order 90+ <= 30+ <= all rated loans",
            )
            for table in ("agg_delinquency_month", "agg_state_month")
        ),
        (
            "curve_never_falls",
            "AC-17",
            BLOCK,
            "agg_default_curve",
            f"({curve})",
            "numerator < earlier",
            "have fewer defaults than the age before",
        ),
        (
            "curve_denominator",
            "AC-17, BRL-15",
            BLOCK,
            "agg_default_curve",
            f"({curve})",
            "denominator <> first_denominator",
            "have another number of original loans than the first age",
        ),
        (
            "loss_balance_known",
            "BRL-04",
            BLOCK,
            "fact_loss",
            "fact_loss",
            "removal_upb IS NULL",
            "have a loss but no balance at removal, so the severity would be wrong",
        ),
        (
            "rate_range",
            "BRL-05, BRL-14",
            WARN,
            "measures",
            " (SELECT measure_type, value FROM agg_delinquency_month UNION ALL SELECT measure_type, value "
            "FROM agg_state_month UNION ALL SELECT measure_type, value FROM agg_default_curve)",
            "measure_type = 'rate' AND NOT value BETWEEN 0 AND 1",
            "are rates outside 0% to 100% (a negative balance can cause this)",
        ),
    )
    results = []
    for name, rule, severity, table, rows, wrong, text in rules:
        failed, checked = ctx.spark.sql(f"SELECT COUNT_IF({wrong}), COUNT(*) FROM {rows}").first()
        detail = f"{failed} of {checked} rows {text}"
        facts = {"table_name": f"gold.{table}", "failed": failed, "checked": checked}
        results.append(Check(name, rule, severity, failed == 0, detail, **facts))
    return results


def comparison_age(ctx: Context) -> list[Check]:
    """Every vintage and segment has a rate at the age at which vintages are compared (BRL-05, AC-02)."""
    age = ctx.settings.comparison_age
    rows = ctx.spark.sql(
        """SELECT vintage, COUNT(DISTINCT segment_key) AS found, MAX(loans_below_age) AS below
        FROM agg_default_curve WHERE loan_age = :age GROUP BY vintage""",
        args={"age": age},
    ).collect()
    groups = ctx.spark.sql("SELECT COUNT(*) FROM dim_segment").first()[0]
    found = {row["vintage"]: row for row in rows}
    results = []
    for (vintage,) in ctx.spark.sql("SELECT DISTINCT vintage FROM dim_loan ORDER BY vintage").collect():
        number, below = (found[vintage]["found"], found[vintage]["below"]) if vintage in found else (0, None)
        detail = f"{number} of {groups} groups have a rate at age {age}"
        if below:
            detail += f", {below} loans are not that old yet (decision O1)"
        facts = {"table_name": "gold.agg_default_curve", "vintage": vintage, "failed": groups - number}
        results.append(Check("comparison_age", "BRL-05, AC-02, O1", WARN, number == groups, detail, **facts))
    return results


def state_totals(ctx: Context) -> list[Check]:
    """All states together = all vintages together, for every month (AC-18: the economic join loses no loan-month)."""
    months, equal = ctx.spark.sql("""
        SELECT COUNT(*), COUNT_IF(adds_up) FROM (
            SELECT month_key, measure, SUM(IF(is_state, numerator, 0)) = SUM(IF(is_state, 0, numerator)) AS adds_up
            FROM (
                SELECT TRUE AS is_state, month_key, measure, numerator FROM agg_state_month
                UNION ALL
                SELECT FALSE AS is_state, month_key, measure, numerator FROM agg_delinquency_month
            )
            WHERE measure IN ('active_loans', 'rate_30_plus_loans', 'rate_90_plus_loans')
            GROUP BY month_key, measure
        )""").first()
    item = "months and measures: active, 30+ and 90+ loans"
    names = ("agg_delinquency_month", "equal in agg_state_month")
    comparison = Comparison("CTL-02", "state_totals", None, item, names[0], months, names[1], equal)
    return [compare(ctx, "state_totals", "CTL-02, AC-18", [comparison])]


def economic_match(ctx: Context) -> list[Check]:
    """Every active loan-month with a published unemployment rate got it (KPI-05, decision O6). List the others."""
    eligible = ctx.spark.sql("""
        SELECT COUNT(*) FROM fact_loan_month AS months
        INNER JOIN dim_loan AS loans ON months.loan_key = loans.loan_key
        INNER JOIN silver_state_unemployment AS published
            ON loans.state_key = published.state_code AND months.month_key = published.month
        WHERE months.exit_code IS NULL AND published.unemployment_rate IS NOT NULL""").first()[0]
    rows = ctx.spark.sql("""
        SELECT months.state_key, states.has_unemployment_series, months.month_key, months.loans, months.is_matched
        FROM (
            SELECT state_key, month_key, SUM(IF(measure = 'active_loans', numerator, 0)) AS loans,
                MAX(IF(measure = 'unemployment_rate', value, NULL)) IS NOT NULL AS is_matched
            FROM agg_state_month GROUP BY state_key, month_key
        ) AS months
        INNER JOIN dim_state AS states ON months.state_key = states.state_key""")
    rows.createOrReplaceTempView("state_months")
    matched, others, without_series, without_month = ctx.spark.sql("""
        SELECT
            COALESCE(SUM(IF(is_matched, loans, 0)), 0),
            COALESCE(SUM(IF(is_matched, 0, loans)), 0),
            ARRAY_SORT(COLLECT_SET(IF(NOT is_matched AND NOT has_unemployment_series, state_key, NULL))),
            ARRAY_SORT(
                COLLECT_SET(IF(NOT is_matched AND has_unemployment_series, DATE_FORMAT(month_key, 'yyyy-MM'), NULL))
            )
        FROM state_months""").first()
    detail = f"{int(matched)} of {eligible} active loan-months with a published rate have it. {int(others)} have none"
    if others:
        reasons = [f"no series for {', '.join(without_series)}"] if without_series else []
        reasons += [f"nothing published for {', '.join(without_month[:12])}"] if without_month else []
        detail += f": {'; '.join(reasons)}"
    facts = {"table_name": "gold.agg_state_month", "failed": eligible - int(matched), "checked": eligible}
    return [Check("economic_match", "AC-18, KPI-05, O6", BLOCK, matched == eligible, detail, **facts)]


def origin(ctx: Context) -> list[Check]:
    """The run identifier of every measure leads to all source files, each with its checksum (AC-20, R3)."""
    runs = " UNION ".join(f"SELECT run_id FROM {name}" for name in MEASURES)
    other_runs = [row["run_id"] for row in ctx.spark.sql(runs).collect() if row["run_id"] != ctx.run_id]
    inputs = ctx.tables.read(RUN_INPUT).where("checksum IS NOT NULL AND loaded_by_run_id IS NOT NULL")
    known = {(row["vintage"], row["file_type"]) for row in inputs.where(inputs["run_id"] == ctx.run_id).collect()}
    vintages = [row["vintage"] for row in ctx.spark.sql("SELECT DISTINCT vintage FROM dim_loan").collect()]
    wanted = {(vintage, kind) for vintage in vintages for kind in ("origination", "performance")}
    wanted |= {(None, "unemployment"), (None, "mortgage_rate")}
    missing = sorted(f"{kind} {vintage or ''}".strip() for vintage, kind in wanted - known)
    detail = f"{len(wanted) - len(missing)} of {len(wanted)} kinds of source files are known for this run"
    if missing:
        detail += f". Without a checksum or a loading run: {', '.join(missing)}"
    if other_runs:
        detail += f". Some measures belong to other runs: {', '.join(sorted(other_runs)[:3])}"
    passed = not missing and not other_runs
    failed = len(missing) + len(other_runs)
    return [Check("origin", "AC-20, R3", BLOCK, passed, detail, RUN_INPUT, failed=failed, checked=len(wanted))]


def business_counts(ctx: Context) -> list[Check]:
    """Count what needs a business rule and is therefore no tag in Silver (R6)."""
    queries = {
        "SEGMENT_UNKNOWN": "SELECT vintage, COUNT_IF(segment_key = 7), COUNT(*) FROM dim_loan GROUP BY vintage",
        # Status RA in a month before the default, or without any default (decision O3).
        "RA_BEFORE_90": """
            SELECT months.vintage,
                COUNT_IF(status_code = 'RA' AND (default_month IS NULL OR month_key < default_month)), COUNT(*)
            FROM fact_loan_month AS months LEFT JOIN fact_default ON months.loan_key = fact_default.loan_key
            GROUP BY months.vintage""",
        "CREDIT_EXIT_NOT_90": """
            SELECT vintage, COUNT_IF(exit_code IN ('02', '03', '09') AND months_delinquent < 3), COUNT(*)
            FROM fact_loan_month GROUP BY vintage""",
    }
    results = []
    for tag, query in queries.items():
        rule = find_rule(tag)
        table = "gold.dim_loan" if tag == "SEGMENT_UNKNOWN" else "gold.fact_loan_month"
        for vintage, number, rows in sorted(ctx.spark.sql(query).collect()):
            detail = f"{number} of {rows} rows"
            facts = {"table_name": table, "vintage": vintage, "failed": number, "checked": rows, "kind": "tag"}
            results.append(Check(tag, rule.rule_id, rule.severity.lower(), True, detail, **facts))
    return results


GOLD_CHECKS = (
    unique_rows,
    references,
    equal_totals,
    order_of_measures,
    comparison_age,
    state_totals,
    economic_match,
    origin,
    business_counts,
)
