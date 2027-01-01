"""fetch-bls against a stand-in for the API: one call, then the saved response (TR-11, TR-12).

No test uses the real API.
"""

import dataclasses
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from bls_stand_in import BlsStandIn, answer_text, good_answer, refused_answer
from conftest import MakeContext
from crp.bronze import fetch_bls
from crp.bronze.bls_responses import complete_responses, state_series
from crp.checks.records import RUN_LOG
from crp.cli import main
from crp.common.context import Context
from crp.common.errors import PipelineError, ServiceUnavailable, UsageError
from crp.common.storage import RAW_UNEMPLOYMENT_FOLDER
from crp.tasks import run_task

KEY = "Made-Up-Key-Of-The-Tests"


@pytest.fixture
def bls() -> Iterator[BlsStandIn]:
    with BlsStandIn() as server:
        yield server


@pytest.fixture
def make_bls_ctx(make_ctx: MakeContext, bls: BlsStandIn, monkeypatch: pytest.MonkeyPatch) -> MakeContext:
    """Contexts that call the stand-in, with a made-up key and no waiting between the attempts."""
    monkeypatch.setenv("CRP_BLS_URL", bls.url)
    monkeypatch.setenv("BLS_API_KEY", KEY)

    def make(**options: object) -> Context:
        ctx = make_ctx(**options)
        ctx.settings = dataclasses.replace(ctx.settings, retry_waits_seconds=(0, 0, 0))
        return ctx

    return make


def in_turn(*answers: Callable[[dict], tuple[int, bytes]]) -> Callable[[dict], tuple[int, bytes]]:
    """Use one answer after the other. The last one stays."""
    waiting = list(answers)

    def answer(request: dict) -> tuple[int, bytes]:
        return (waiting.pop(0) if len(waiting) > 1 else waiting[0])(request)

    return answer


def http_error(status: int) -> Callable[[dict], tuple[int, bytes]]:
    return lambda _: (status, b"made-up error page")


def saved_files(ctx: Context) -> list[str]:
    return ctx.storage.list_files(RAW_UNEMPLOYMENT_FOLDER)


def files_with(folder: Path, text: str) -> list[Path]:
    files = [path for path in folder.rglob("*") if path.is_file()]
    assert files
    return [path for path in files if text.lower().encode() in path.read_bytes().lower()]


@pytest.mark.tc(43)
def test_two_requests_then_the_saved_response(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    first = fetch_bls.run(make_bls_ctx(run_id="run-1"))
    assert [len(request["seriesid"]) for request in bls.requests] == [50, 1]
    assert {(request["startyear"], request["endyear"]) for request in bls.requests} == {("2007", "2026")}
    second = fetch_bls.run(make_bls_ctx(run_id="run-2"))
    assert len(bls.requests) == 2
    assert first == second
    assert first.rows_out == 51 * 234


def test_answers_are_saved_byte_by_byte(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    ctx = make_bls_ctx()
    fetch_bls.run(ctx)
    names = saved_files(ctx)
    assert all(re.fullmatch(r"raw/bls/unemployment/retrieved_at=\d{8}T\d{6}Z/part-[12]\.json", name) for name in names)
    for name, request in zip(names, bls.requests, strict=True):
        with ctx.storage.open(name) as file:
            assert file.read() == good_answer(request | {"registrationkey": KEY})[1]


def test_saved_response_needs_no_key(make_bls_ctx: MakeContext, monkeypatch: pytest.MonkeyPatch) -> None:
    fetch_bls.run(make_bls_ctx())
    monkeypatch.delenv("BLS_API_KEY")
    assert fetch_bls.run(make_bls_ctx()).rows_out == 51 * 234


def test_no_key_and_no_response_says_what_to_do(
    make_bls_ctx: MakeContext, bls: BlsStandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BLS_API_KEY")
    with pytest.raises(UsageError, match=r"\.env\.example.*add-raw"):
        fetch_bls.run(make_bls_ctx())
    assert bls.requests == []


def test_refresh_calls_again_and_keeps_the_old_response(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    ctx = make_bls_ctx()
    fetch_bls.run(ctx)
    fetch_bls.run(make_bls_ctx(refresh_bls=True))
    assert len(bls.requests) == 4
    first, second = complete_responses(ctx)
    assert first.retrieved_at < second.retrieved_at
    assert len(saved_files(ctx)) == 4


def test_nothing_is_saved_when_the_second_part_fails(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    ctx = make_bls_ctx()
    bls.answer = in_turn(good_answer, http_error(400))
    with pytest.raises(PipelineError, match="HTTP 400"):
        fetch_bls.run(ctx)
    assert saved_files(ctx) == []


@pytest.mark.parametrize("damage", ["part 2 is missing", "part 1 is cut off"])
def test_an_incomplete_saved_response_does_not_count(
    make_bls_ctx: MakeContext, bls: BlsStandIn, damage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    ctx = make_bls_ctx()
    fetch_bls.run(ctx)
    parts = [Path(ctx.storage.root) / name for name in saved_files(ctx)]
    if damage == "part 2 is missing":
        parts[1].unlink()
    else:
        parts[0].write_bytes(parts[0].read_bytes()[:1000])
    assert complete_responses(ctx) == []
    assert "bls_response_not_used" in capsys.readouterr().out
    fetch_bls.run(ctx)
    assert len(bls.requests) == 4


def test_a_refusal_with_http_200_is_not_repeated(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    ctx = make_bls_ctx()
    bls.answer = lambda _: refused_answer("The daily limit of requests is reached.")
    with pytest.raises(PipelineError, match="REQUEST_NOT_PROCESSED: The daily limit") as caught:
        run_task(ctx, "fetch-bls")
    assert not isinstance(caught.value, ServiceUnavailable)
    assert len(bls.requests) == 1
    assert saved_files(ctx) == []


@pytest.mark.parametrize("body", [b"<html>made-up page</html>", b"[]", b'{"status": "REQUEST_SUCCEEDED"}'])
def test_an_answer_in_another_format_is_refused(make_bls_ctx: MakeContext, bls: BlsStandIn, body: bytes) -> None:
    ctx = make_bls_ctx()
    bls.answer = lambda _: (200, body)
    with pytest.raises(PipelineError, match="BLS API"):
        fetch_bls.run(ctx)
    assert saved_files(ctx) == []


def test_an_answer_without_a_requested_series_is_refused(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    ctx = make_bls_ctx()
    bls.answer = lambda request: good_answer(request | {"seriesid": request["seriesid"][1:]})
    with pytest.raises(PipelineError, match="lacks 1 series"):
        fetch_bls.run(ctx)
    assert saved_files(ctx) == []


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_busy_service_is_asked_again(make_bls_ctx: MakeContext, bls: BlsStandIn, status: int) -> None:
    ctx = make_bls_ctx()
    bls.answer = in_turn(http_error(status), good_answer)
    run_task(ctx, "fetch-bls")
    assert len(bls.requests) == 3
    assert len(complete_responses(ctx)) == 1


def test_a_busy_service_stops_the_step_after_four_attempts(make_bls_ctx: MakeContext, bls: BlsStandIn) -> None:
    bls.answer = http_error(503)
    with pytest.raises(ServiceUnavailable, match=r"after 4 attempts.*HTTP 503"):
        run_task(make_bls_ctx(), "fetch-bls")
    assert len(bls.requests) == 4


def test_no_connection_gives_exit_code_75(
    make_bls_ctx: MakeContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CRP_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CRP_AREA", raising=False)
    with BlsStandIn() as stopped:
        monkeypatch.setenv("CRP_BLS_URL", stopped.url)
    # The command reads its own settings, so the waits are switched off here.
    monkeypatch.setattr("crp.tasks.sleep", lambda _: None)
    assert main(["fetch-bls", "--env", "dev", "--source", "files"]) == 75
    output = capsys.readouterr().out
    assert "no connection after 4 attempts" in output
    assert KEY not in output


@pytest.mark.tc(22)
@pytest.mark.parametrize("place", ["message of a refusal", "message of a good answer", "footnote"])
def test_the_key_is_never_saved_or_shown(
    make_bls_ctx: MakeContext, bls: BlsStandIn, tmp_path: Path, capfd: pytest.CaptureFixture[str], place: str
) -> None:
    """The API may repeat the key, also in small letters."""
    text = f"Text with the key {KEY.lower()}."

    def answer(request: dict) -> tuple[int, bytes]:
        if place == "message of a refusal":
            return refused_answer(text)
        content = json.loads(good_answer(request)[1])
        if place == "footnote":
            content["Results"]["series"][0]["data"][0]["footnotes"] = [{"text": text}]
        return 200, answer_text(content["Results"]["series"], [text] if place != "footnote" else [])

    bls.answer = answer
    ctx = make_bls_ctx()
    with pytest.raises(PipelineError) as caught:
        run_task(ctx, "fetch-bls")
    assert saved_files(ctx) == []
    logged = ctx.tables.read(RUN_LOG).select("error").first()["error"]
    output = "".join(capfd.readouterr())
    assert "fetch-bls" in output
    for shown in (str(caught.value), logged, output):
        assert KEY.lower() not in shown.lower()
    assert files_with(tmp_path, KEY) == []


@pytest.mark.tc(22)
def test_the_key_is_in_no_file_after_a_good_run(
    make_bls_ctx: MakeContext, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    run_task(make_bls_ctx(), "fetch-bls")
    assert KEY not in "".join(capfd.readouterr())
    assert files_with(tmp_path, KEY) == []


def test_the_settings_name_51_series() -> None:
    assert len(state_series()) == 51
    assert state_series()["LASST480000000000003"] == "TX"
    assert not {"GU", "PR", "VI"} & set(state_series().values())
