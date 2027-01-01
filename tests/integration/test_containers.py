"""The path of the real data: through a Kafka broker and S3 storage, both in containers (Technical Design §8.2).

The rules of each step are tested without containers. Here only what differs is tested: the broker and the storage.
Start them first:  docker compose -f compose.yaml -f compose.dev.yaml up --detach --wait
"""

import secrets
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

import crp.bronze.load_bronze as load_bronze
from conftest import MakeContext, context_in
from crp.common.context import Context, TaskResult
from crp.common.message import topic_name
from crp.producer import produce
from crp.producer.add_raw import add_raw
from crp.silver.build_silver import LOAN_TABLES as SILVER_TABLES
from crp.silver.quarantine import QUARANTINE
from crp.tasks import run_task
from crp.verify.area import delete_area
from stored import content

pytestmark = pytest.mark.containers
ORIGINATION, PERFORMANCE = "bronze.loan_origination_raw", "bronze.loan_performance_raw"


@pytest.fixture(scope="module")
def make_ctx(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> Iterator[MakeContext]:
    """Return a function that makes a context for Kafka and S3. The area is new and is removed at the end."""
    home, area = tmp_path_factory.mktemp("containers"), f"verify-{secrets.token_hex(4)}"

    def make(**options: object) -> Context:
        return context_in(home, area=area, source="kafka", **options)

    yield make
    ctx = make()
    delete_area(ctx.settings, ctx.storage)


@pytest.fixture(scope="module")
def loaded(make_ctx: MakeContext, made_up_files: Path) -> Context:
    """The vintage 2007, sent and loaded once."""
    ctx = make_ctx(run_id="first", vintages=(2007,))
    assert add_raw(ctx, made_up_files) == 5  # two loan files, the mortgage rates and two saved BLS responses
    run_task(ctx, "check-files")
    assert produce.run(ctx) == TaskResult(rows_in=1_094, rows_out=1_094)
    assert load_bronze.run(ctx) == TaskResult(rows_out=1_094)
    return ctx


def test_a_delta_table_can_be_written_and_read_through_s3(make_ctx: MakeContext) -> None:
    ctx = make_ctx()
    name = "ops.try_out"
    ctx.tables.create(name, "vintage INT, amount DECIMAL(12,2)", partition_by="vintage")
    values = "VALUES (2007, 1.10BD), (2015, 2.20BD) AS t(vintage, amount)"
    rows = ctx.spark.sql(f"SELECT vintage, CAST(amount AS DECIMAL(12,2)) AS amount FROM {values}")
    ctx.tables.replace_vintages(name, rows, (2007, 2015))
    later = rows.where("vintage = 2015").withColumn("amount", F.expr("CAST(3.30 AS DECIMAL(12,2))"))
    ctx.tables.replace_vintages(name, later, (2015,))
    assert ctx.storage.root.startswith("s3a://")
    assert ctx.tables.version(name) == 2
    assert [tuple(map(str, row)) for row in ctx.tables.read(name).orderBy("vintage").collect()] == [
        ("2007", "1.10"),
        ("2015", "3.30"),
    ]


@pytest.mark.tc(12)
def test_the_broker_holds_every_line_with_the_oldest_month_first(loaded: Context, made_up_files: Path) -> None:
    kafka = loaded.settings.kafka
    messages = (
        loaded.spark.read.format("kafka")
        .option("kafka.bootstrap.servers", kafka.bootstrap_servers)
        .option("subscribe", topic_name(kafka, "performance"))
        .load()
    )
    line = F.get_json_object(F.col("value").cast("string"), "$.raw_line").alias("line")
    sent = messages.orderBy("offset").select(F.col("key").cast("string"), line, "partition").collect()
    lines = (made_up_files / "sample_perf_2007.txt").read_text(encoding="utf-8").splitlines()
    assert {row["key"]: row["line"] for row in sent} == {
        f"48|2007|performance|{number}": line for number, line in enumerate(lines, start=1)
    }
    assert {row["partition"] for row in sent} == {0}
    months = [month for row in sent if (month := row["line"].split("|")[1]).isdigit() and month[4:] <= "12"]
    assert months == sorted(months)


@pytest.mark.tc(11)
@pytest.mark.tc(37)
def test_sending_again_and_a_load_that_stops_halfway_change_nothing(
    loaded: Context, make_ctx: MakeContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two more copies of every line wait in one batch. The rows are stored, but the position in the topic is not."""
    before = {table: content(loaded, table) for table in (ORIGINATION, PERFORMANCE)}
    assert [len(rows) for rows in before.values()] == [97, 997]
    second, third = (make_ctx(run_id=name, vintages=(2007,)) for name in ("second", "third"))
    produce.run(second)
    produce.run(third)
    store = load_bronze.store_new_lines

    def store_and_stop(batch: object, target: str) -> None:
        store(batch, target)
        raise RuntimeError("the power is gone")

    with monkeypatch.context() as patch:
        patch.setattr(load_bronze, "store_new_lines", store_and_stop)
        with pytest.raises(Exception, match="the power is gone"):
            load_bronze.run(third)
    load_bronze.run(third)
    # With a new disk, the position is lost and everything is read from the start of the topic.
    shutil.rmtree(third.settings.folders.work / "checkpoints")
    load_bronze.run(third)
    assert {table: content(third, table) for table in before} == before


@pytest.mark.tc(13)
def test_the_way_on_to_silver(loaded: Context) -> None:
    for step in ("load-economic", "build-silver", "check-silver"):
        run_task(loaded, step)
    rows = {kind: loaded.tables.read(table).count() for kind, table in SILVER_TABLES.items()}
    records = loaded.tables.read(QUARANTINE).select("record_key").distinct().count()
    assert sum(rows.values()) + records == 1_094
    assert records > 0
