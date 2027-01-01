"""One JSON line per event on standard output (Technical Design §6.9)."""

import json
import sys
from datetime import UTC, datetime

from crp.common.masking import mask


def log_event(event: str, **facts: object) -> None:
    """Print the event with its facts. Empty facts are left out, texts are masked."""
    record: dict[str, object] = {"time": datetime.now(UTC).isoformat(timespec="seconds"), "event": event}
    record.update({name: _plain(value) for name, value in facts.items() if value is not None})
    print(json.dumps(record), file=sys.stdout, flush=True)


def _plain(value: object) -> object:
    """Keep numbers. Every text is masked on its own, so one private text does not hide the other facts."""
    return value if isinstance(value, int | float) else mask(str(value))
