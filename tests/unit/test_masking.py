"""Nothing private may reach a log, an error text or an ops table (NFR-03, BRL-07)."""

import json

import pytest
from pyspark.sql import SparkSession

from crp.common.log import log_event
from crp.common.masking import mask, mask_error

LOAN_ID = "F07Q19900001"
# There is no quarter 5, but an identifier with a mistake can still belong to a real loan.
WRONG_ID = "F07Q59900001"
# Put together here, because a complete line in this file would look like real data to tools/privacy_check.py.
LINE = "|".join([LOAN_ID, "200702", "100000.00", "0", *[""] * 29, "SERVICER", ""])


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        (f"loan {LOAN_ID} is wrong", "loan <loan id> is wrong"),
        (f"loan {WRONG_ID} has no such quarter", "loan <loan id> has no such quarter"),
        (f"Cannot read: {LINE}", "<source line>"),
        ("part of a line a|b|c|d|e|f here", "<source line>"),
        ("a table | with | few | columns", "a table | with | few | columns"),
        ("The value 'ABC12' of the type", "The value <value> of the type"),
        ('the value "12 34" cannot be cast', "the value <value> cannot be cast"),
        ("line 12 of sample_orig_2007.txt", "line 12 of sample_orig_2007.txt"),
    ],
)
def test_private_content_is_replaced(text: str, masked: str) -> None:
    assert mask(text) == masked


@pytest.mark.parametrize("name", ["BLS_API_KEY", "CRP_S3_ACCESS_KEY", "CRP_S3_SECRET_KEY"])
def test_keys_are_replaced(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, "not-a-real-key-123")
    assert mask("request with not-a-real-key-123 failed") == "request with <key> failed"


def test_an_error_becomes_one_short_line() -> None:
    error = ValueError(f"first\n  second {LOAN_ID}\nthird\nfourth " + "x" * 900)
    assert mask_error(error) == "ValueError: first second <loan id> third"
    assert len(mask_error(ValueError("x" * 900))) == 500


def test_a_log_line_is_json_without_private_content(capsys: pytest.CaptureFixture[str]) -> None:
    log_event("task_finished", rows_in=3, error=f"bad line {LINE}", rows_out=None)
    record = json.loads(capsys.readouterr().out)
    assert record["event"] == "task_finished"
    assert record["rows_in"] == 3
    assert "rows_out" not in record
    assert LOAN_ID not in record["error"]


def test_messages_of_spark_hold_no_private_content(spark: SparkSession) -> None:
    """Spark prints a failed task by itself, with the text of every error behind it (config/log4j2.properties)."""
    java = spark._jvm
    log4j = java.org.apache.logging.log4j
    console = log4j.LogManager.getContext(False).getConfiguration().getAppender("console")
    # Only the first 12 lines of an error are printed, so its cause may be missing. It must never appear unmasked.
    cause = java.java.lang.RuntimeException(f"Cannot read {LINE}")
    text = f"The value 'ABC12' of the type STRING cannot be cast, {LOAN_ID}, {WRONG_ID}"
    error = java.java.lang.RuntimeException(text, cause)
    event = (
        log4j.core.impl.Log4jLogEvent.newBuilder()
        .setLoggerName("org.apache.spark.executor.Executor")
        .setLevel(log4j.Level.ERROR)
        .setMessage(log4j.message.SimpleMessage(f"Task failed while reading {LINE}"))
        .setThrown(error)
        .build()
    )
    printed = console.getLayout().toSerializable(event)
    assert "ERROR Executor: <source line>" in printed
    assert "the value <value> of the type STRING cannot be cast, <loan id>, <loan id>" in printed
    assert not [private for private in (LOAN_ID, WRONG_ID, "SERVICER", "ABC12") if private in printed]
