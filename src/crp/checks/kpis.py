"""KPI-01 to KPI-05 of the requirements, calculated from the ops tables and Gold (build specification §8)."""

from pyspark.sql import functions as F

from crp.checks.check import INFO
from crp.checks.gates import critical_checks, reconciled_vintages
from crp.checks.records import DQ_RESULT, RECONCILIATION, RUN_INPUT, RUN_LOG, add_records
from crp.common.context import Context
from crp.common.log import log_event
from crp.gold.grains import MEASURES

_KIND = "kpi"
# PC-01 to PC-03: a vintage is complete when each of these tables has all its measures for it.
_VINTAGE_MEASURES = [name for name, grain in MEASURES.items() if grain[0] == "vintage"]


def record_kpis(ctx: Context) -> None:
    """Store the KPIs of this run: before the export copies them, and in close-run when the run stopped earlier.

    They are stored again only when a check has run since, for example because a failed step was repeated.
    """
    is_kpi, time = F.col("kind") == _KIND, F.col("recorded_at")
    results = ctx.tables.read(DQ_RESULT).where(F.col("run_id") == ctx.run_id)
    is_stored = results.agg(F.max(F.when(is_kpi, time)) > F.max(F.when(~is_kpi, time))).first()[0]
    if is_stored:
        return
    kpis = [_critical_checks(ctx), _repeat_run(ctx), _reconciled_vintages(ctx), _complete_vintages(ctx), _matched(ctx)]
    shared = {"layer": "run", "kind": _KIND, "severity": INFO}
    add_records(ctx, DQ_RESULT, [shared | kpi for kpi in kpis])
    for kpi in kpis:
        log_event("kpi", run_id=ctx.run_id, name=kpi["name"], passed=kpi["passed"], detail=kpi["detail"])


def _kpi(name: str, rule: str, passed: bool | None, detail: str, failed: int | None, checked: int | None) -> dict:
    """`passed` says whether the target is reached. None: it could not be measured in this run."""
    return {"name": name, "rule": rule, "passed": passed, "detail": detail, "failed": failed, "checked": checked}


def _critical_checks(ctx: Context) -> dict:
    """KPI-01: passed critical checks."""
    checked, passed = critical_checks(ctx, ctx.run_id).agg(F.count("*"), F.count_if("passed")).first()
    share = f"{passed / checked:.1%}" if checked else "none"
    detail = f"{share}: {passed} of {checked} critical checks passed. Target 100%"
    return _kpi("KPI-01", "OBJ-01", checked > 0 and passed == checked, detail, checked - passed, checked)


def _repeat_run(ctx: Context) -> dict:
    """KPI-02: the same source files give the same totals as in the last successful run that used them."""
    if not ctx.tables.exists(RUN_INPUT):
        return _kpi("KPI-02", "OBJ-01, AC-21", None, "Not measured: this run made no measures", None, None)
    files = (
        ctx.tables.read(RUN_INPUT)
        .groupBy("run_id")
        .agg(F.array_sort(F.collect_set(F.concat_ws(" ", "source_file", "checksum"))).alias("files"))
    )
    own = files.where(F.col("run_id") == ctx.run_id).select("files")
    finished = ctx.tables.read(RUN_LOG).where("task = 'check-gold' AND status = 'succeeded'")
    earlier = (
        finished.where(F.col("run_id") != ctx.run_id)
        .join(files.join(own, "files", "left_semi"), "run_id")
        .agg(F.max_by("run_id", "recorded_at"))
        .first()[0]
    )
    if earlier is None:
        return _kpi("KPI-02", "OBJ-01, AC-21", None, "Not measured: no earlier run with the same files", None, None)
    totals = ctx.tables.read(RECONCILIATION).where(F.col("control").isin("CTL-02", "CTL-03"))
    key = ["control", "name", "vintage", "item"]
    latest = totals.groupBy("run_id", *key).agg(F.max_by("right_value", "recorded_at").alias("total"))
    now = latest.where(F.col("run_id") == ctx.run_id).drop("run_id")
    before = latest.where(F.col("run_id") == earlier).drop("run_id").withColumnRenamed("total", "total_before")
    same_vintage = F.col("now.vintage").eqNullSafe(F.col("before.vintage"))
    same_item = (F.col("now.name") == F.col("before.name")) & (F.col("now.item") == F.col("before.item"))
    same = (F.col("now.control") == F.col("before.control")) & same_vintage & same_item
    pairs = now.alias("now").join(before.alias("before"), same)
    checked, different = pairs.agg(F.count("*"), F.count_if(F.col("total") != F.col("total_before"))).first()
    detail = f"{different} of {checked} totals (rows and loss) differ from run {earlier} with the same files. Target 0"
    return _kpi("KPI-02", "OBJ-01, AC-21", checked > 0 and different == 0, detail, different, checked)


def _reconciled_vintages(ctx: Context) -> dict:
    """KPI-03: vintages with all lines of their files and the expected number of loans."""
    return _vintage_kpi(ctx, "KPI-03", "OBJ-02, AC-11", reconciled_vintages(ctx), "are loaded and reconciled")


def _complete_vintages(ctx: Context) -> dict:
    """KPI-04: vintages with every delinquency, default and loss measure."""
    good = set(ctx.settings.vintages)
    for name in _VINTAGE_MEASURES:
        if not ctx.tables.exists(f"gold.{name}"):
            good.clear()
            continue
        rows = ctx.tables.read(f"gold.{name}")
        wanted = rows.select("measure").distinct().count()
        found = rows.groupBy("vintage").agg(F.count_distinct("measure").alias("measures")).collect()
        good &= {row["vintage"] for row in found if row["measures"] == wanted}
    return _vintage_kpi(ctx, "KPI-04", "OBJ-02, PC-01 to PC-03", good, "have all measures")


def _vintage_kpi(ctx: Context, name: str, rule: str, good: set[int], text: str) -> dict:
    wanted = len(ctx.settings.vintages)
    names = f" ({', '.join(map(str, sorted(good)))})" if good else ""
    return _kpi(
        name, rule, len(good) == wanted, f"{len(good)} of {wanted} vintages {text}{names}", wanted - len(good), wanted
    )


def _matched(ctx: Context) -> dict:
    """KPI-05: active loan-months with the unemployment rate that was published for them (decision O6)."""
    rows = ctx.tables.read(DQ_RESULT).where((F.col("run_id") == ctx.run_id) & (F.col("name") == "economic_match"))
    row = rows.orderBy(F.desc("recorded_at")).first()
    if row is None or not row["checked"]:
        return _kpi("KPI-05", "OBJ-03, O6", None, "Not measured: this run made no measures", None, None)
    share = (row["checked"] - row["failed"]) / row["checked"]
    return _kpi("KPI-05", "OBJ-03, O6", row["passed"], f"{share:.2%}: {row['detail']}", row["failed"], row["checked"])
