"""Small Gold and ops tables for the tests of the public version and the export. No real data."""

import random
from datetime import date
from decimal import Decimal

from crp.checks.records import DQ_RESULT, RECONCILIATION, RUN_INPUT, RUN_LOG, SOURCE_MANIFEST, add_records
from crp.common.context import Context
from crp.export.agg_rows import AggRow
from crp.gold.grains import MEASURES
from unit.made_up_rows import Shape, aggregate, count, in_month, random_loans, state, vintage_month

# This world has values from 9 and from 10 loans for all four kinds of measures, and its public version can be proven.
SEED = 20
SHAPE = Shape(vintages=3, segments=7, states=5, months=12, loans=(60, 160), late=0.15)
# The first vintage starts with 6 loans. That is too few for the public version, which leaves this month out.
EARLY_MONTH = date(2006, 12, 1)
EARLIER_RUN = "earlier-run"
OTHER_RUN = "other-run"
LOAN_ID = "F07Q19900001"

_TYPES = {
    "vintage": "int",
    "segment_key": "int",
    "loan_age": "int",
    "default_year": "int",
    "year": "int",
    "month_key": "date",
}
_RESULTS = (
    "measure string, measure_type string, numerator decimal(18,2), denominator decimal(18,2), loans_behind int, "
    "value decimal(18,6), low_observations boolean"
)
_CURVE = ", age_complete boolean, loans_below_age int, late_entry_loans int, unresolved_defaults int"
_ORIGIN = ", run_id string, release string, data_cut_off date"


def measures() -> list[AggRow]:
    rows = aggregate(random_loans(random.Random(SEED), SHAPE))
    rows += in_month([*state("S0", 6, 0, 0), *vintage_month(2007, 6, 0, 0)], EARLY_MONTH)
    rows.append(count("agg_state_month", ("S0", EARLY_MONTH), "active_loans", 6))
    months = {row.grain for row in rows if row.table == "agg_state_month"}
    economy = [
        AggRow("agg_state_month", grain, name, "economic", None, None, 0, Decimal("0.051000"))
        for grain in months
        for name in ("unemployment_rate", "mortgage_rate")
    ]
    return rows + economy


def write_measures(ctx: Context, rows: list[AggRow] | None = None) -> None:
    """Write the seven agg_ tables with the columns of the table contract."""
    rows = measures() if rows is None else rows
    limit = ctx.settings.limits.low_observations
    for table, grain in MEASURES.items():
        is_curve = table == "agg_default_curve"
        columns = ", ".join(f"{name} {_TYPES.get(name, 'string')}" for name in grain)
        values = []
        for row in rows:
            if row.table != table:
                continue
            marked = row.measure_type in ("rate", "average", "severity") and row.loans_behind < limit
            beside = (True, 2, row.loans_behind // 3, int(row.numerator) // 2) if is_curve else ()
            origin = (ctx.run_id, ctx.settings.release, ctx.settings.data_cut_off)
            values.append((*row.grain, *row[2:-1], marked, *beside, *origin))
        schema = f"{columns}, {_RESULTS}{_CURVE if is_curve else ''}{_ORIGIN}"
        ctx.tables.replace(f"gold.{table}", ctx.spark.createDataFrame(values, schema))


def write_dimensions(ctx: Context) -> None:
    """Write the dimensions, also the one with loan IDs, which must never be exported."""
    tables = {
        "dim_segment": ([(0, "All"), (7, "Unknown")], "segment_key int, segment_name string"),
        "dim_month": (
            [(date(2007, 1, 1), 2007, 1, False), (date(2020, 4, 1), 2020, 4, True)],
            "month_key date, year int, month int, in_covid_policy_period boolean",
        ),
        "dim_state": (
            [("S0", "Made-up state", True)],
            "state_key string, state_name string, has_unemployment_series boolean",
        ),
        "dim_exit_code": ([("01", "Prepaid"), ("not ended", "Not ended")], "exit_code string, exit_name string"),
        "dim_loan": (
            [(1, LOAN_ID, 2007, 1, "S0", date(2007, 2, 1))],
            "loan_key bigint, loan_id string, vintage int, segment_key int, state_key string, first_payment_month date",
        ),
    }
    for name, (rows, schema) in tables.items():
        ctx.tables.replace(f"gold.{name}", ctx.spark.createDataFrame(rows, schema))


def write_run_records(ctx: Context) -> None:
    """The run uses the origination file of an earlier run. A third run has nothing to do with the measures."""
    runs = (EARLIER_RUN, OTHER_RUN, ctx.run_id)
    file = {"file_type": "origination", "vintage": 2007, "checksum": "0" * 64}
    sent = [file | {"run_id": run, "source_file": f"{run}.txt", "status": "sent", "lines": 94} for run in runs]
    add_records(ctx, SOURCE_MANIFEST, sent)
    add_records(ctx, RUN_LOG, [{"run_id": run, "task": "produce", "status": "succeeded"} for run in runs])
    add_records(ctx, RECONCILIATION, [{"run_id": run, "control": "CTL-01", "passed": True} for run in runs])
    check = {"layer": "gold", "kind": "check", "name": "made_up", "severity": "block", "passed": True}
    add_records(ctx, DQ_RESULT, [check | {"run_id": run} for run in runs])
    used = ((ctx.run_id, EARLIER_RUN), (ctx.run_id, ctx.run_id), (OTHER_RUN, OTHER_RUN))
    inputs = [
        file | {"run_id": run, "source_file": f"{loaded}.txt", "loaded_by_run_id": loaded} for run, loaded in used
    ]
    add_records(ctx, RUN_INPUT, inputs)
