"""fetch-bls: get the state unemployment once from the BLS API and save the answers unchanged (IR-02, TR-11, TR-12)."""

import http.client
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from itertools import batched

from crp.bronze.bls_responses import TIME_FORMAT, complete_responses, read_answer, state_series
from crp.common.context import Context, TaskResult
from crp.common.errors import PipelineError, ServiceUnavailable, UsageError
from crp.common.log import log_event
from crp.common.masking import mask
from crp.common.settings import Bls
from crp.common.storage import RAW_UNEMPLOYMENT_FOLDER

KEY_VARIABLE = "BLS_API_KEY"
SERIES_PER_REQUEST = 50  # the limit of the API
_TIMEOUT_SECONDS = 60


def run(ctx: Context) -> TaskResult:
    """Reuse the latest saved response. Call the API only if there is none, or if the owner asks for a new one."""
    saved = complete_responses(ctx)
    if saved and not ctx.refresh_bls:
        log_event("bls_response_reused", run_id=ctx.run_id, place=saved[-1].folder)
        return TaskResult(rows_out=sum(part.values for part in saved[-1].parts))
    key = _read_key()
    groups = batched(sorted(state_series()), SERIES_PER_REQUEST)
    # Everything is received and checked before the first file is saved.
    answers = [_get_answer(ctx, key, list(series)) for series in groups]
    folder = _save(ctx, answers)
    log_event("bls_response_saved", run_id=ctx.run_id, place=folder, requests=len(answers))
    values = sum(len(entry["data"]) for content in answers for entry in read_answer(content)["Results"]["series"])
    return TaskResult(rows_out=values)


def _read_key() -> str:
    key = os.environ.get(KEY_VARIABLE, "").strip()
    if not key:
        raise UsageError(
            f"The BLS API must be called, but {KEY_VARIABLE} is not set. Set it as .env.example explains, or copy "
            "a saved response into the raw area with add-raw (folder bls/retrieved_at=<time>/)"
        )
    return key


def _get_answer(ctx: Context, key: str, series: list[str]) -> bytes:
    """Return one answer exactly as received, after all checks."""
    content = _post(ctx.settings.bls, key, series)
    # The API can repeat the key in its messages. The texts below must be safe to log.
    without_key = re.sub(re.escape(key).encode(), b"<key>", content, flags=re.IGNORECASE)
    answer = read_answer(without_key)
    for message in (answer.get("message") or [])[:5]:
        log_event("bls_message", run_id=ctx.run_id, text=str(message))
    if without_key != content:
        raise PipelineError("The answer of the BLS API holds the key, so it was not saved. Tell the BLS about it")
    missing = sorted(set(series) - {entry["seriesID"] for entry in answer["Results"]["series"]})
    if missing:
        raise PipelineError(f"The answer of the BLS API lacks {len(missing)} series, the first is {missing[0]}")
    return content


def _post(bls: Bls, key: str, series: list[str]) -> bytes:
    body = {
        "seriesid": series,
        "startyear": str(bls.first_year),
        "endyear": str(bls.last_year),
        "registrationkey": key,
    }
    request = urllib.request.Request(
        bls.url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "crp-pipeline"}
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        error.close()
        text = f"The BLS API answered with HTTP {error.code}"
        if error.code == 429 or error.code >= 500:
            raise ServiceUnavailable(text) from error
        raise PipelineError(f"{text}. Check the address in the settings (bls.url) and the key") from error
    except (OSError, http.client.HTTPException) as error:
        raise ServiceUnavailable(mask(f"The BLS API did not answer. {type(error).__name__}: {error}")) from error


def _save(ctx: Context, answers: list[bytes]) -> str:
    while True:
        folder = f"{RAW_UNEMPLOYMENT_FOLDER}/retrieved_at={datetime.now(UTC).strftime(TIME_FORMAT)}"
        if not ctx.storage.list_files(folder):
            break
        # A saved response is never overwritten, also not by a second call within the same second.
        time.sleep(0.2)
    for number, content in enumerate(answers, start=1):
        ctx.storage.write(f"{folder}/part-{number}.json", io.BytesIO(content))
    return folder
