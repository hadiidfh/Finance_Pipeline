"""Delta tables, found by their path: <root>/<layer>/<table>. Every write is one Delta commit."""

from collections.abc import Iterable, Mapping

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StructType

from crp.common.errors import PipelineError
from crp.common.storage import Storage


class Tables:
    def __init__(self, spark: SparkSession, storage: Storage) -> None:
        self._spark = spark
        self._storage = storage

    def path(self, name: str) -> str:
        """Return the address of a table such as silver.loan_performance."""
        return self._storage.spark_path(name.replace(".", "/"))

    def exists(self, name: str) -> bool:
        return self._storage.exists(f"{name.replace('.', '/')}/_delta_log")

    def read(self, name: str, vintages: Iterable[int] | None = None) -> DataFrame:
        """Return a table, or only its rows of the given vintages."""
        if not self.exists(name):
            raise PipelineError(f"The table {name} does not exist yet. Run the earlier steps first.")
        rows = self._spark.read.format("delta").load(self.path(name))
        return rows if vintages is None else rows.where(F.col("vintage").isin(list(vintages)))

    def create(self, name: str, columns: str, partition_by: str | None = None) -> None:
        """Create an empty table if it is missing. `columns` is the SQL list of columns."""
        partition = f"PARTITIONED BY ({partition_by})" if partition_by else ""
        self._spark.sql(f"CREATE TABLE IF NOT EXISTS delta.`{self.path(name)}` ({columns}) USING delta {partition}")

    def replace(self, name: str, rows: DataFrame) -> None:
        """Replace the whole table. Readers see the old version until the commit."""
        rows.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(self.path(name))

    def replace_vintages(self, name: str, rows: DataFrame, vintages: Iterable[int]) -> None:
        """Replace the given vintages together and keep the others."""
        selected = ", ".join(str(int(vintage)) for vintage in vintages)
        (
            rows.write.format("delta")
            .mode("overwrite")
            .option("replaceWhere", f"vintage IN ({selected})")
            .partitionBy("vintage")
            .save(self.path(name))
        )

    def append(self, name: str, rows: list[Mapping[str, object]], schema: StructType) -> None:
        """Add a few rows made in Python, for the ops tables."""
        if rows:
            values = [tuple(row.get(field) for field in schema.names) for row in rows]
            frame = self._spark.createDataFrame(values, schema).coalesce(1)
            frame.write.format("delta").mode("append").save(self.path(name))

    def version(self, name: str) -> int:
        """Return the number of the latest commit."""
        history = self._spark.sql(f"DESCRIBE HISTORY delta.`{self.path(name)}` LIMIT 1")
        return int(history.first()["version"])
