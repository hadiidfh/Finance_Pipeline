"""The command python -m crp: options, exit codes and error texts. The whole command is driven by verify."""

import json
from collections.abc import Callable

import pytest
from py4j.protocol import Py4JError

import crp.cli
from crp.common.context import Context
from crp.common.errors import CheckFailed, NotBuilt, PipelineError, ServiceUnavailable
from crp.tasks import TASKS


@pytest.fixture(autouse=True)
def own_folders(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRP_HOME", str(tmp_path_factory.mktemp("cli")))


def last_event(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    return json.loads(capsys.readouterr().out.splitlines()[-1])


def test_help_names_every_step(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as end:
        crp.cli.main(["--help"])
    text = capsys.readouterr().out
    assert end.value.code == 0
    assert all(name in text for name in [*TASKS, "run", "verify", "add-raw"])


@pytest.mark.parametrize("arguments", [[], ["build-everything"], ["run", "--env", "test"], ["run", "--mode", "half"]])
def test_a_wrong_command_ends_with_code_2(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as end:
        crp.cli.main(arguments)
    assert end.value.code == 2


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["run", "--env", "prod", "--source", "files"], "--source files is not allowed in prod"),
        (["run", "--vintage", "2008"], "Unknown vintages [2008]"),
        (["run", "--run-id", "a b"], "A run identifier has 3 to 100"),
        (["add-raw", "--source", "files"], "add-raw needs --from"),
    ],
)
def test_a_wrong_option_is_explained(arguments: list[str], message: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert crp.cli.main(arguments) == 2
    event = last_event(capsys)
    assert event["event"] == "command_failed"
    assert message in event["error"]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (PipelineError("x"), 1),
        (CheckFailed("x"), 3),
        (NotBuilt("x"), 4),
        (ServiceUnavailable("x"), 75),
        (ZeroDivisionError("x"), 1),
    ],
)
def test_every_kind_of_failure_has_its_exit_code(
    error: Exception, code: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(ctx: Context) -> None:
        raise error

    monkeypatch.setattr("crp.tasks.run_all", fail)
    assert crp.cli.main(["run", "--source", "files"]) == code
    assert last_event(capsys)["event"] == "command_failed"


def test_ctrl_c_ends_without_a_traceback(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def stop(ctx: Context) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("crp.tasks.run_all", stop)
    assert crp.cli.main(["run", "--source", "files"]) == 130
    assert last_event(capsys)["event"] == "command_interrupted"


def test_an_error_after_ctrl_c_is_an_interruption(
    press_ctrl_c: Callable[[], None], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def stop(ctx: Context) -> None:
        press_ctrl_c()
        raise Py4JError("An error occurred while calling o63.load")

    monkeypatch.setattr("crp.tasks.run_all", stop)
    assert crp.cli.main(["run", "--source", "files"]) == 130
    assert last_event(capsys)["event"] == "command_interrupted"


def test_an_unexpected_error_shows_no_traceback_and_no_data(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(ctx: Context) -> None:
        line = "F07Q19900001|200702|1|0|3|357||||"
        raise ValueError(f"cannot read {line}")

    monkeypatch.setattr("crp.tasks.run_all", fail)
    assert crp.cli.main(["run", "--source", "files"]) == 1
    printed = capsys.readouterr()
    assert "Traceback" not in printed.out + printed.err
    assert "9900001" not in printed.out + printed.err
    assert '"error": "ValueError: <source line>"' in printed.out


def test_a_new_run_identifier_is_printed(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[Context] = []
    monkeypatch.setattr("crp.tasks.run_all", seen.append)
    assert crp.cli.main(["run", "--source", "files", "--vintage", "2015", "2007", "2015"]) == 0
    assert last_event(capsys) | {"time": ""} == {"time": "", "event": "run_id_created", "run_id": seen[0].run_id}
    assert seen[0].vintages == (2015, 2007)
