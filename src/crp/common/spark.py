"""One Spark session in local mode, with Delta Lake and, for S3, the storage client."""

import os
from pathlib import Path

from pyspark.sql import SparkSession

from crp.common.errors import UsageError
from crp.common.interrupt import ctrl_c_waits
from crp.common.settings import CONFIG_FOLDER, Settings
from crp.common.storage import s3_keys


def build_session(settings: Settings, use_s3: bool) -> SparkSession:
    """Start Spark. Nothing is downloaded: the JAR files must be on the disk already."""
    work = settings.folders.work / "spark"
    work.mkdir(parents=True, exist_ok=True)
    options = {
        "spark.driver.memory": settings.spark.driver_memory,
        "spark.driver.extraClassPath": f"{_jars_folder()}/*",
        # Spark's own messages can quote values from the data. This file removes loan IDs and source lines.
        "spark.driver.extraJavaOptions": (
            f"-Dlog4j2.configurationFile=file:{CONFIG_FOLDER / 'log4j2.properties'} -Duser.timezone=UTC"
        ),
        "spark.local.dir": str(work),
        "spark.sql.warehouse.dir": str(work / "warehouse"),
        "spark.sql.session.timeZone": "UTC",
        "spark.sql.shuffle.partitions": settings.spark.shuffle_partitions,
        # Spark would look for extra filters in every combination of the 35 parsed columns. For the Silver tables this
        # alone fills the memory before any row is read. The filters that it can find are of no use here.
        "spark.sql.constraintPropagation.enabled": "false",
        # Spark 4.1 fills in named parameters (:run_id) in its parser. The parser of Delta 4.3 replaces that one and
        # leaves them open. With this setting Spark fills them in later, as earlier versions did.
        "spark.sql.legacy.parameterSubstitution.constantsOnly": "true",
        "spark.sql.extensions": "io.delta.sql.DeltaSparkSessionExtension",
        "spark.sql.catalog.spark_catalog": "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        # The default of 50 is made for tables with millions of files.
        "spark.databricks.delta.snapshotPartitions": 2,
        "spark.ui.enabled": "false",
        "spark.ui.showConsoleProgress": "false",
        # Without its web page, nobody reads what Spark remembers about finished queries. By default it keeps 1,000.
        "spark.sql.ui.retainedExecutions": 10,
        "spark.ui.retainedJobs": 10,
        "spark.ui.retainedStages": 10,
    }
    if use_s3:
        options |= _s3_options(settings)
    # Spark has hundreds of threads, and the C library keeps freed memory back for groups of them. In a complete run
    # that was 1 GB on top of the 1 GB that driver_memory allows. Java reads this variable when it starts.
    os.environ.setdefault("MALLOC_ARENA_MAX", "2")
    builder = SparkSession.builder.master(settings.spark.master).appName("crp")
    for name, value in options.items():
        builder = builder.config(name, value)
    with ctrl_c_waits():
        return builder.getOrCreate()


def _jars_folder() -> Path:
    folder = Path(os.environ.get("CRP_JARS_DIR", "~/.crp/jars")).expanduser()
    if not list(folder.glob("delta-spark_*.jar")):
        raise UsageError(f"No Delta Lake JAR in {folder}. Run: python tools/get_jars.py")
    return folder


def _s3_options(settings: Settings) -> dict[str, object]:
    # The keys go to Java through the environment, so they never appear in a Spark setting or a log.
    os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"] = s3_keys()
    provider = "software.amazon.awssdk.auth.credentials.EnvironmentVariableCredentialsProvider"
    return {
        "spark.hadoop.fs.s3a.endpoint": settings.storage.s3_endpoint,
        "spark.hadoop.fs.s3a.endpoint.region": "us-east-1",
        "spark.hadoop.fs.s3a.path.style.access": "true",
        "spark.hadoop.fs.s3a.aws.credentials.provider": provider,
    }
