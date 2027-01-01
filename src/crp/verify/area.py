"""A storage area of its own for one test, and the real command that works in it."""

import contextlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pyarrow import fs

from crp.common.errors import UsageError
from crp.common.masking import mask
from crp.common.settings import REPOSITORY, Settings, load_settings
from crp.common.storage import Storage, raw_loan_path, s3_keys

AREA_PREFIX = "verify-"
_TIMEOUT_SECONDS = 1200


@dataclass(frozen=True)
class CommandResult:
    label: str
    exit_code: int
    output: str
    seconds: float

    def events(self) -> list[dict[str, object]]:
        """Return the JSON lines of the pipeline. Other lines come from Java."""
        found = []
        for line in self.output.splitlines():
            with contextlib.suppress(json.JSONDecodeError):
                found.append(json.loads(line))
        return [event for event in found if isinstance(event, dict)]

    @property
    def error(self) -> str:
        """Return the masked reason that the command gave, or its last line."""
        reasons = [str(event["error"]) for event in self.events() if event.get("event") == "command_failed"]
        lines = [line for line in self.output.splitlines() if line.strip()]
        return mask((reasons or lines or ["no output"])[-1])


@dataclass
class Area:
    """One area. `variables` are the environment variables that lead every command into it."""

    env: str
    source: str
    variables: dict[str, str]
    commands: list[CommandResult] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.settings = settings_with(self.variables, self.env)
        self.storage = Storage(self.settings, self.source)
        name = self.variables["CRP_AREA"]
        # These tests write and delete. They must never reach the tables of another area.
        if not name.startswith(AREA_PREFIX) or name not in self.storage.root:
            raise UsageError(f"The settings of {self.env} do not allow a storage area for tests")

    def run(self, task: str, *options: str, run_id: str | None = None) -> CommandResult:
        """Run `python -m crp <task>` as a separate process and keep its output."""
        arguments = [task, "--env", self.env, "--source", self.source, *options]
        if run_id:
            arguments += ["--run-id", run_id]
        clock = time.monotonic()
        done = subprocess.run(
            [sys.executable, "-m", "crp", *arguments],
            env=os.environ | self.variables,
            cwd=REPOSITORY,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=_TIMEOUT_SECONDS,
            check=False,
        )
        result = CommandResult(
            " ".join(filter(None, (task, run_id))), done.returncode, done.stdout, time.monotonic() - clock
        )
        self.commands.append(result)
        return result

    def count_messages(self) -> int:
        """Return the number of messages that wait or were read, in both topics."""
        topics = (self.settings.kafka.origination_topic, self.settings.kafka.performance_topic)
        if self.source == "files":
            folders = [self.settings.folders.work / "messages" / topic for topic in topics]
            return sum(_count_lines(path) for folder in folders for path in folder.glob("*.jsonl"))
        return sum(_kafka_messages(self.settings.kafka.bootstrap_servers, topic) for topic in topics)

    def replace_raw_file(self, kind: str, vintage: int, file: Path) -> None:
        """Overwrite a file in the raw area, as somebody without add-raw could do."""
        with file.open("rb") as content:
            self.storage.write(raw_loan_path(self.settings, kind, vintage), content)

    def delete(self) -> None:
        delete_area(self.settings, self.storage)


def delete_area(settings: Settings, storage: Storage) -> None:
    """Remove tables, raw files and topics of a test. Local folders disappear with their temporary folder."""
    if not storage.is_s3:
        return
    folder = storage.root.removeprefix("s3a://")
    if not folder.rpartition("/")[2].startswith(AREA_PREFIX):
        raise UsageError(f"{folder} is not the area of a test, so it is not deleted")
    _delete_topics(settings)
    access_key, secret_key = s3_keys()
    scheme, _, host = settings.storage.s3_endpoint.partition("://")
    files = fs.S3FileSystem(
        access_key=access_key, secret_key=secret_key, endpoint_override=host, scheme=scheme, region="us-east-1"
    )
    if files.get_file_info(folder).type != fs.FileType.NotFound:
        files.delete_dir(folder)


def settings_with(variables: Mapping[str, str], env: str) -> Settings:
    """Read the settings as a command with these environment variables reads them."""
    with _environment(variables):
        return load_settings(env, Path(variables["CRP_ROOT"]) / "config")


@contextlib.contextmanager
def _environment(variables: Mapping[str, str]) -> Iterator[None]:
    before = {name: os.environ.get(name) for name in variables}
    os.environ.update(variables)
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


def _count_lines(path: Path) -> int:
    with path.open("rb") as file:
        return sum(1 for _ in file)


def _kafka_messages(servers: str, topic: str) -> int:
    from confluent_kafka import Consumer, TopicPartition

    consumer = Consumer({"bootstrap.servers": servers, "group.id": "verify", "enable.auto.commit": False})
    try:
        found = consumer.list_topics(timeout=30).topics.get(topic)
        if found is None:
            return 0
        limits = [consumer.get_watermark_offsets(TopicPartition(topic, part), timeout=30) for part in found.partitions]
        return sum(high - low for low, high in limits)
    finally:
        consumer.close()


def _delete_topics(settings: Settings) -> None:
    from confluent_kafka.admin import AdminClient

    admin = AdminClient({"bootstrap.servers": settings.kafka.bootstrap_servers})
    wanted = {settings.kafka.origination_topic, settings.kafka.performance_topic}
    present = sorted(wanted & set(admin.list_topics(timeout=30).topics))
    if present:
        for waiting in admin.delete_topics(present).values():
            waiting.result(timeout=30)
