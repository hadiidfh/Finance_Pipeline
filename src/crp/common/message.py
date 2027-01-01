"""The Kafka message, version 1 (Technical Design §6.4). The producer writes it, the Bronze loader reads it."""

import json
from dataclasses import dataclass

# Read by Spark. The names are the fields of the JSON text below.
MESSAGE_SCHEMA = """
    key string, raw_line string, source_file string, line_no bigint, release string, vintage int, run_id string"""


@dataclass(frozen=True)
class FileHeader:
    """What all messages of one file have in common."""

    kind: str
    source_file: str
    release: str
    vintage: int
    run_id: str

    def key(self, line_no: int) -> str:
        """Return the same key for the same line in every run, so a line that is sent again is not stored again."""
        return f"{self.release}|{self.vintage}|{self.kind}|{line_no}"

    def message(self, line_no: int, line: str) -> str:
        """Return the message for one source line. The line itself is not changed."""
        fields = {
            "key": self.key(line_no),
            "raw_line": line,
            "source_file": self.source_file,
            "line_no": line_no,
            "release": self.release,
            "vintage": self.vintage,
            "run_id": self.run_id,
        }
        return json.dumps(fields, ensure_ascii=False, separators=(",", ":"))


def topic_name(kafka: object, kind: str) -> str:
    """Return the topic of a file kind from the Kafka settings."""
    return getattr(kafka, f"{kind}_topic")
