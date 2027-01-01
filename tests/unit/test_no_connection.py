"""Kafka or the storage does not answer: the message says which one, and the step is tried again."""

from pathlib import Path

import pytest

from conftest import context_in
from crp.common.errors import ServiceUnavailable
from crp.producer import channels
from crp.tasks import is_connection_error

# Nothing listens on this port.
NOWHERE = "localhost:1"


def test_a_broker_that_does_not_answer_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(channels, "_TIMEOUT_SECONDS", 1)
    with pytest.raises(ServiceUnavailable, match=f"Kafka does not answer at {NOWHERE}: ") as caught:
        channels.create_topic(NOWHERE, "dev.main.loan.origination")
    assert is_connection_error(caught.value)


@pytest.mark.tc(11)
def test_a_message_that_was_not_stored_stops_the_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(channels, "_DELIVERY_SECONDS", 1)
    channel = channels.KafkaChannel(NOWHERE, "dev.main.loan.origination")
    channel.send("48|2007|origination|1", "{}")
    with pytest.raises(ServiceUnavailable, match=r"Kafka did not store all messages of topic dev.main.loan.orig"):
        channel.confirm()


def test_storage_that_does_not_answer_is_a_connection_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CRP_S3_ACCESS_KEY", "CRP_S3_SECRET_KEY"):
        monkeypatch.setenv(name, "made-up-key-for-a-test")
    monkeypatch.setenv("CRP_S3_ENDPOINT", f"http://{NOWHERE}")
    ctx = context_in(tmp_path, source="kafka")
    with pytest.raises(OSError, match=r"(?i)connect to server") as caught:
        ctx.storage.exists("raw/anything")
    assert is_connection_error(caught.value)
