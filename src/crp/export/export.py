"""export: the results as Parquet files for the report, a private and a public version (CMP-07, FR-10, FR-18)."""

from datetime import UTC, date, datetime
from functools import reduce
from pathlib import Path

import pyarrow.parquet as pq
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from crp.checks.gates import require_checked_gold
from crp.checks.kpis import record_kpis
from crp.checks.records import DQ_RESULT, RECONCILIATION, RUN_INPUT, RUN_LOG, SOURCE_MANIFEST
from crp.common.context import Context, TaskResult
from crp.common.errors import CheckFailed, PipelineError
from crp.common.settings import CONFIG_FOLDER, read_yaml
from crp.export.build_public import describe, find_leaks
from crp.export.replace_folder import replace_folder

# Both versions are written out name by name. A new table is exported only when someone adds it here.
# dim_loan and the fact tables stay inside: they hold single loans, and no page of the report needs them.
_DIMENSIONS = ("dim_segment", "dim_month", "dim_state", "dim_exit_code")
PRIVATE_MEASURES = (
    "agg_delinquency_month",
    "agg_default_curve",
    "agg_loss_segment",
    "agg_exit",
    "agg_default_outcome",
    "agg_forbearance_year",
    "agg_state_month",
)
PUBLIC_MEASURES = (
    "pub_delinquency_month",
    "pub_default_curve",
    "pub_loss_segment",
    "pub_exit",
    "pub_default_outcome",
    "pub_forbearance_year",
    "pub_state_month",
)
# Record table -> the columns that name one record. A step that was repeated in the same run has added its records
# again, and the report gets the last ones. The run log keeps every attempt.
_RUN_RECORDS = {
    DQ_RESULT: ("run_id", "layer", "kind", "name", "rule", "table_name", "vintage"),
    RECONCILIATION: ("run_id", "control", "name", "vintage", "item"),
    RUN_LOG: ("run_id", "task", "started_at"),
    SOURCE_MANIFEST: ("run_id", "source_file", "report_month", "status"),
    RUN_INPUT: ("run_id", "vintage", "source_file"),
}

Version = dict[str, DataFrame]


def run(ctx: Context) -> TaskResult:
    """Write both versions beside the last export, check them, then replace the last export as a whole."""
    run_info = _run_info(ctx)
    measured_by = run_info.first()["run_id"]
    require_checked_gold(ctx, measured_by)
    # Again, because this step can also be started alone, after a build-public that failed or belongs to an older run.
    findings = find_leaks(ctx)
    if findings:
        raise CheckFailed(f"Nothing is exported, the public version is not proven. {describe(findings)}")
    if measured_by == ctx.run_id:
        # The report shows them, so they must be in ops.dq_result before it is copied.
        record_kpis(ctx)

    dimensions = {name: ctx.tables.read(f"gold.{name}") for name in _DIMENSIONS}
    versions: dict[str, Version] = {
        "private": {
            **dimensions,
            **{name: ctx.tables.read(f"gold.{name}") for name in PRIVATE_MEASURES},
            **_run_records(ctx, measured_by),
            "run_info": run_info,
        },
        "public": {
            **dimensions,
            **{name: ctx.tables.read(f"gold.{name}") for name in PUBLIC_MEASURES},
            "run_info": run_info,
        },
    }
    with replace_folder(ctx.settings.folders.export) as folder:
        for name, version in versions.items():
            _write(folder / name, version)
        rows = sum(_check(folder / name, version) for name, version in versions.items())
    return TaskResult(rows_in=rows, rows_out=rows)


def _run_info(ctx: Context) -> DataFrame:
    """Return one row with the run behind the measures and the texts that every page shows (NFR-05)."""
    names = (*PRIVATE_MEASURES, *PUBLIC_MEASURES)
    origins = [ctx.tables.read(f"gold.{name}").select("run_id", "release", "data_cut_off") for name in names]
    found = reduce(DataFrame.unionByName, origins).distinct().collect()
    if len(found) != 1:
        runs = ", ".join(sorted({str(row["run_id"]) for row in found})) or "none"
        raise PipelineError(
            f"The measures and their public version must come from one run, found: {runs}. "
            "Run build-measures, check-gold and build-public again"
        )
    texts = _report_texts(ctx)
    columns = ", ".join(f"{name} string" for name in texts)
    return ctx.spark.createDataFrame(
        [(*found[0], datetime.now(UTC), *texts.values())],
        f"run_id string, release string, data_cut_off date, created_at timestamp, {columns}",
    )


def _report_texts(ctx: Context) -> dict[str, str]:
    settings = ctx.settings
    values: dict[str, int | date] = {
        "comparison_age": settings.comparison_age,
        "low_observations": settings.limits.low_observations,
        "assistance_plan_start": settings.periods.assistance_plan_start,
        "covid_start": settings.periods.covid_start,
        "covid_end": settings.periods.covid_end,
    }
    return {name: text.format(**values) for name, text in read_yaml(CONFIG_FOLDER / "report_texts.yaml").items()}


def _run_records(ctx: Context, run_id: str) -> Version:
    """Return the records of the run behind the measures, and of the earlier runs that loaded its files (R3)."""
    used = ctx.tables.read(RUN_INPUT).where(F.col("run_id") == run_id)
    loaded_by = [row[0] for row in used.select("loaded_by_run_id").distinct().collect()]
    is_behind = F.col("run_id").isin({run_id, *loaded_by})
    records = {}
    for table, key in _RUN_RECORDS.items():
        newest_first = Window.partitionBy(*key).orderBy(F.desc("recorded_at"))
        rows = ctx.tables.read(table).where(is_behind).withColumn("place", F.row_number().over(newest_first))
        records[table.removeprefix("ops.")] = rows.where("place = 1").drop("place")
    return records


def _write(folder: Path, version: Version) -> None:
    folder.mkdir()
    for name, rows in version.items():
        # Sorted by every column, so that two runs with the same content write the same file.
        pq.write_table(rows.orderBy(*rows.columns).toArrow(), folder / f"{name}.parquet")


def _check(folder: Path, version: Version) -> int:
    """Read the files again and compare them with the tables. Return the number of rows."""
    files = {path.stem: pq.read_metadata(path) for path in folder.iterdir()}
    if files.keys() != version.keys():
        different = ", ".join(sorted(files.keys() ^ version.keys()))
        raise PipelineError(f"The new {folder.name} export has missing or unknown files: {different}. Run export again")
    for name, rows in version.items():
        expected, found = rows.count(), files[name].num_rows
        if found != expected:
            raise PipelineError(f"{folder.name}/{name}.parquet has {found} rows, the table has {expected}")
    return sum(file.num_rows for file in files.values())
