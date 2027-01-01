"""The second calculation of the measures, its comparison with the stored tables, and the reader without Spark."""

import io
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from crp.common.errors import PipelineError
from crp.verify.check_public import compare_commits
from crp.verify.check_rules import compare_measures
from crp.verify.outcome import Status
from crp.verify.own_measures import Loan, Record, month, segment
from crp.verify.stored_tables import commit_times, read_rows

START = month(2019, 1)


def _loan(*records, first_payment=START):
    """Each record: status, exit code, loss, plan. One record per month."""
    rows = [
        Record(START + number, Decimal(100), status, code, loss, Decimal(100), plan)
        for number, (status, code, loss, plan) in enumerate(records)
    ]
    return Loan(2015, 1, "OH", first_payment, rows)


def _late(status, plan=""):
    return status, "", None, plan


CURRENT = _late("00")


@pytest.mark.tc(9)
@pytest.mark.parametrize(
    ("records", "outcome"),
    [
        ([_late("03"), ("04", "03", Decimal(5), "")], "ended with a qualifying loss"),
        ([_late("03"), ("04", "09", None, "")], "ended, loss not available"),
        ([_late("03"), ("04", "15", Decimal(5), ""), CURRENT], "sold (code 15)"),
        ([_late("03"), ("00", "01", None, "")], "ended with another code"),
        ([_late("03"), CURRENT], "recovered and still active"),
        ([_late("03"), _late("01")], "unresolved: still delinquent"),
        ([_late("03"), _late("RA")], "unresolved: RA"),
        ([_late("03"), _late("XX")], "unresolved: XX"),
    ],
)
def test_the_own_calculation_knows_every_outcome(records, outcome):
    loan = _loan(CURRENT, *records)
    assert (loan.outcome, loan.age(loan.default.month)) == (outcome, 2)


def test_a_credit_exit_without_90_days_is_a_default_and_60_days_are_not():
    assert _loan(CURRENT, ("01", "03", None, "")).default.month == START + 1
    assert _loan(_late("02", "F"), _late("RA"), _late("XX")).default is None


def test_the_plan_counts_only_in_the_month_of_the_default():
    assert _loan(_late("03", "F")).forbearance_group == "during forbearance"
    assert _loan(_late("02", "F"), _late("03")).forbearance_group == "outside forbearance"


@pytest.mark.parametrize(
    ("fico", "ltv", "key"), [(679, 80, 1), (680, 80, 2), (740, 80, 3), (679, 81, 4), (739, 81, 5), (9999, 80, 7)]
)
def test_segment_borders(fico, ltv, key):
    fields = [str(fico), *[""] * 10, str(ltv)]
    assert segment(fields) == key


def test_every_difference_of_a_measure_is_named_and_empty_groups_may_be_listed():
    own = {(2007, "01", "loans"): {"numerator": 2, "value": Decimal(2)}}
    good = {"vintage": 2007, "exit_code": "01", "measure": "loans", "numerator": Decimal("2.00"), "value": Decimal(2)}
    empty = good | {"exit_code": "96", "numerator": Decimal(0), "loans_behind": 0, "value": Decimal(0)}
    assert compare_measures("agg_exit", own, [good, empty]).status is Status.PASS
    assert "value is 3, own calculation 2" in compare_measures("agg_exit", own, [good | {"value": 3}]).differences[0]
    assert "only in the own calculation" in compare_measures("agg_exit", own, [empty]).differences[0]
    extra = empty | {"numerator": Decimal(1), "loans_behind": 1}
    assert "only in the table" in compare_measures("agg_exit", own, [good, extra]).differences[0]
    assert "repeat a grain" in compare_measures("agg_exit", own, [good, good]).differences[0]


def test_a_private_table_written_by_the_public_steps_is_found():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    steps = [(start, start + timedelta(seconds=9))]
    before, inside = [start - timedelta(seconds=1)], [start + timedelta(seconds=1)]
    assert compare_commits(steps, {"gold.agg_exit": before}).status is Status.PASS
    assert compare_commits(steps, {"gold.agg_exit": before + inside}).differences == ("gold.agg_exit: was written",)
    assert compare_commits([], {"gold.agg_exit": before}).status is Status.FAIL


class _Files(dict):
    """A storage that lives in memory."""

    def open(self, path):
        return io.BytesIO(self[path])


@pytest.fixture
def storage():
    def parquet(**columns):
        target = io.BytesIO()
        pq.write_table(pa.table(columns), target)
        return target.getvalue()

    def log(*actions):
        return "\n".join(map(json.dumps, actions)).encode()

    def added(path, vintage):
        return {"add": {"path": path, "partitionValues": {"vintage": vintage}}}

    def schema(*names):
        fields = [{"name": name, "type": "integer"} for name in names]
        return {"metaData": {"schemaString": json.dumps({"fields": fields})}}

    folder = "gold/t"
    return _Files(
        {
            f"{folder}/_delta_log/{0:020}.json": log(schema("vintage", "a"), added("v=1/one%20.parquet", "2007")),
            f"{folder}/_delta_log/{1:020}.json": log(
                {"commitInfo": {"timestamp": 1000}}, schema("vintage", "a", "b"), added("two.parquet", "2015")
            ),
            f"{folder}/_delta_log/{2:020}.json": log({"remove": {"path": "v=1/one%20.parquet"}}),
            f"{folder}/v=1/one .parquet": parquet(a=[1, 2]),
            f"{folder}/two.parquet": parquet(a=[3], b=[4]),
        }
    )


def test_a_table_is_read_as_it_was_after_each_commit(storage):
    old = [{"vintage": 2007, "a": 1}, {"vintage": 2007, "a": 2}]
    assert read_rows(storage, "gold.t", 0) == old
    new = {"vintage": 2015, "a": 3, "b": 4}
    assert read_rows(storage, "gold.t", 1) == [*(row | {"b": None} for row in old), new]
    assert read_rows(storage, "gold.t", 2) == [new]
    assert commit_times(storage, "gold.t", 2) == [datetime(1970, 1, 1, 0, 0, 1, tzinfo=UTC)]


def test_a_table_with_deletion_vectors_is_refused(storage):
    action = {"add": {"path": "x", "partitionValues": {}, "deletionVector": {"cardinality": 1}}}
    storage[f"gold/t/_delta_log/{3:020}.json"] = json.dumps(action).encode()
    with pytest.raises(PipelineError, match="deletion vectors"):
        read_rows(storage, "gold.t", 3)


def test_months_are_numbers():
    assert month(2020, 1) - month(2019, 12) == 1
    assert date(2020, 1, 1).year * 12 == month(2020, 1)
