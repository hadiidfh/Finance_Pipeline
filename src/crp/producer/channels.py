"""Two ways to deliver messages: to Kafka, or to local files when no containers are wanted.

Both deliver the same message text. `confirm` returns only after every message is stored safely, and gives the number
of messages since the last call.
"""

import re
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

from confluent_kafka import KafkaError, KafkaException, Message, Producer
from confluent_kafka.admin import AdminClient, NewTopic

from crp.common.context import Context
from crp.common.errors import PipelineError, ServiceUnavailable
from crp.common.message import topic_name

_TIMEOUT_SECONDS = 30
_DELIVERY_SECONDS = 120


class Channel(Protocol):
    def send(self, key: str, message: str) -> None: ...

    def confirm(self) -> int: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None: ...


def open_channel(ctx: Context, kind: str, vintage: int) -> Channel:
    topic = topic_name(ctx.settings.kafka, kind)
    if ctx.source == "files":
        return FileChannel(messages_folder(ctx, kind), f"{ctx.run_id}-{vintage}")
    create_topic(ctx.settings.kafka.bootstrap_servers, topic)
    return KafkaChannel(ctx.settings.kafka.bootstrap_servers, topic)


def messages_folder(ctx: Context, kind: str) -> Path:
    """Return the folder that takes the place of a topic with --source files."""
    return ctx.settings.folders.work / "messages" / topic_name(ctx.settings.kafka, kind)


class FileChannel:
    """One file with a message per line. Its name appears only when the whole source file is written."""

    def __init__(self, folder: Path, name: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        plain_name = re.sub(r"[^A-Za-z0-9-]", "-", name)
        self._final = folder / f"{plain_name}.jsonl"
        # Spark does not read files that start with a dot, so it never sees half a file.
        self._unfinished = folder / f".{plain_name}.unfinished"
        self._file = self._unfinished.open("w", encoding="utf-8", newline="\n")
        self._waiting = 0

    def send(self, key: str, message: str) -> None:
        self._file.write(message + "\n")
        self._waiting += 1

    def confirm(self) -> int:
        self._file.flush()
        confirmed, self._waiting = self._waiting, 0
        return confirmed

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._file.close()
        if error is None:
            self._unfinished.replace(self._final)


class KafkaChannel:
    def __init__(self, servers: str, topic: str) -> None:
        self._topic = topic
        self._confirmed = 0
        self._error: KafkaError | None = None
        # The broker stores each message once and in order, also when the client has to send it again.
        settings = {
            "bootstrap.servers": servers,
            "enable.idempotence": True,
            "acks": "all",
            "compression.type": "zstd",
            "linger.ms": 50,
            "message.timeout.ms": _DELIVERY_SECONDS * 1000,
        }
        self._producer = Producer(settings, logger=None)

    def send(self, key: str, message: str) -> None:
        while True:
            try:
                self._producer.produce(self._topic, message.encode(), key.encode(), on_delivery=self._delivered)
                break
            except BufferError:
                self._producer.poll(0.5)  # the local queue is full: wait until the broker has taken some
        self._producer.poll(0)

    def confirm(self) -> int:
        """Wait for the broker. An unconfirmed message stops the run (FR-01)."""
        # A little longer than the client itself tries, so that its own reason arrives first.
        waiting = self._producer.flush(_DELIVERY_SECONDS + 5)
        if self._error or waiting:
            reason = self._error.str() if self._error else f"{waiting} messages are not confirmed"
            raise ServiceUnavailable(f"Kafka did not store all messages of topic {self._topic}: {reason}")
        confirmed, self._confirmed = self._confirmed, 0
        return confirmed

    def _delivered(self, error: KafkaError | None, message: Message) -> None:
        if error:
            self._error = self._error or error
        else:
            self._confirmed += 1

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if error is not None:
            self._producer.purge()


def create_topic(servers: str, topic: str) -> None:
    """Create the topic if it is missing. One partition keeps the months in order (TR-02)."""
    admin = AdminClient({"bootstrap.servers": servers, "socket.timeout.ms": 10_000})
    try:
        if topic in admin.list_topics(timeout=_TIMEOUT_SECONDS).topics:
            return
        waiting = admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)])
        waiting[topic].result(timeout=_TIMEOUT_SECONDS)
    except KafkaException as error:
        reason = error.args[0]
        if reason.code() == KafkaError.TOPIC_ALREADY_EXISTS:
            return
        if reason.retriable() or reason.code() in (KafkaError._TRANSPORT, KafkaError._TIMED_OUT):
            raise ServiceUnavailable(f"Kafka does not answer at {servers}: {reason.str()}") from error
        raise PipelineError(f"The topic {topic} could not be created: {reason.str()}") from error
