"""The answers of the BLS API in the raw area: which ones are complete, and what they hold (IR-02, TR-11).

One retrieval is a folder raw/bls/unemployment/retrieved_at=<time>/ with part-1.json, part-2.json and so on.
"""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache

from crp.common.context import Context
from crp.common.errors import PipelineError
from crp.common.log import log_event
from crp.common.settings import CONFIG_FOLDER, read_yaml
from crp.common.storage import RAW_UNEMPLOYMENT_FOLDER

TIME_FORMAT = "%Y%m%dT%H%M%SZ"
_PART = re.compile(rf"(?P<folder>{RAW_UNEMPLOYMENT_FOLDER}/retrieved_at=(?P<time>\d{{8}}T\d{{6}}Z))/part-\d+\.json")


class UnusableAnswer(PipelineError):
    """The text is not a successful answer of the API."""


@dataclass(frozen=True)
class SavedPart:
    path: str
    checksum: str
    series: list[dict]

    @property
    def values(self) -> int:
        return sum(len(entry["data"]) for entry in self.series)

    @property
    def source_file(self) -> str:
        """Every retrieval has a part-1.json, so the folder belongs to the name."""
        return "/".join(self.path.split("/")[-2:])


@dataclass(frozen=True)
class SavedResponse:
    folder: str
    retrieved_at: datetime
    parts: tuple[SavedPart, ...]


@cache
def state_series() -> dict[str, str]:
    """Return the state of every series that is needed. The ID holds the FIPS code of the state."""
    states = read_yaml(CONFIG_FOLDER / "state_fips.yaml")
    return {f"LASST{entry['fips']}0000000000003": entry["state"] for entry in states if entry["unemployment_series"]}


def read_answer(content: bytes) -> dict:
    """Return the answer as Python values. HTTP 200 can hold a refusal, so the field `status` decides."""
    try:
        answer = json.loads(content)
        status, messages = answer["status"], answer.get("message") or []
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise UnusableAnswer("The answer is not in the format of the BLS API") from error
    if status != "REQUEST_SUCCEEDED":
        raise UnusableAnswer(f"The BLS API refused the request, status {status}: {' '.join(map(str, messages))}")
    try:
        complete = all(entry["seriesID"] and isinstance(entry["data"], list) for entry in answer["Results"]["series"])
    except (KeyError, TypeError) as error:
        raise UnusableAnswer("The answer of the BLS API holds no list of series") from error
    if not complete:
        raise UnusableAnswer("The answer of the BLS API holds a series without its ID or its values")
    return answer


def complete_responses(ctx: Context) -> list[SavedResponse]:
    """Return the saved responses that hold every needed series, the oldest first."""
    folders: dict[str, list[str]] = defaultdict(list)
    for path in ctx.storage.list_files(RAW_UNEMPLOYMENT_FOLDER):
        if match := _PART.fullmatch(path):
            folders[match["folder"]].append(path)
    responses = []
    for folder, paths in sorted(folders.items()):
        try:
            parts = tuple(_read_part(ctx, path) for path in paths)
        except UnusableAnswer as error:
            log_event("bls_response_not_used", run_id=ctx.run_id, place=folder, reason=str(error))
            continue
        missing = state_series().keys() - {entry["seriesID"] for part in parts for entry in part.series}
        if missing:
            reason = f"{len(missing)} of {len(state_series())} series are missing, so a part is missing or damaged"
            log_event("bls_response_not_used", run_id=ctx.run_id, place=folder, reason=reason)
            continue
        time = datetime.strptime(folder.partition("retrieved_at=")[2], TIME_FORMAT).replace(tzinfo=UTC)
        responses.append(SavedResponse(folder, time, parts))
    return responses


def _read_part(ctx: Context, path: str) -> SavedPart:
    with ctx.storage.open(path) as file:
        content = file.read()
    return SavedPart(path, hashlib.sha256(content).hexdigest(), read_answer(content)["Results"]["series"])
