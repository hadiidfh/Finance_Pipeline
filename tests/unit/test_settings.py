"""Settings are checked before a run starts. A wrong file must stop the command with the place of the mistake."""

import dataclasses
import shutil
from pathlib import Path

import pytest

from crp.common.context import Context
from crp.common.errors import UsageError
from crp.common.settings import CONFIG_FOLDER, ENVIRONMENTS, load_settings

BUSINESS_VALUES = "release data_cut_off vintages limits periods segments comparison_age source_files".split()


@pytest.fixture
def config(tmp_path: Path) -> Path:
    return Path(shutil.copytree(CONFIG_FOLDER, tmp_path / "config"))


def change(config: Path, old: str, new: str) -> None:
    path = config / "dev.yaml"
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_business_values_are_the_same_in_every_environment() -> None:
    by_environment = [load_settings(name) for name in ENVIRONMENTS]
    for name in BUSINESS_VALUES:
        values = [getattr(settings, name) for settings in by_environment]
        assert values[0] == values[1] == values[2], name


def test_values_have_the_types_that_the_code_needs() -> None:
    settings = load_settings("prod")
    assert str(settings.limits.loss_parts_tolerance) == "0.01"
    assert (settings.data_cut_off.year, settings.data_cut_off.month) == (2026, 6)
    assert settings.expected_loans == {2007: 50_000, 2015: 50_000, 2020: 50_000}
    assert isinstance(settings.folders.work, Path)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("  low_observations: 100 ", "  low_observation: 100 ", r"unknown entries \['low_observation'\], missing"),
        ('release: "48"', "", r"missing entries \['release'\]"),
        ("  low_observations: 100 ", '  low_observations: "100" ', r"dev.yaml.limits.low_observations: expected int"),
        ("  public_min_loans: 10 ", "  public_min_loans: 0 ", "public_min_loans must be above 0"),
        ("covid_start: 2020-03-01", "covid_start: 2024-03-01", "covid_start is after covid_end"),
        ("  fico_middle: 680", "  fico_middle: 750", "fico_middle must be below fico_high"),
        ("2020: 270", "2021: 270", r"expected_loans needs a number above 0 for the vintages \[2020\]"),
        ("environment: dev", "environment: prod", "says environment 'prod'"),
        ("${CRP_KAFKA_SERVERS:-localhost:29092}", "${CRP_NOT_SET}", "CRP_NOT_SET is not set"),
    ],
)
def test_a_wrong_settings_file_names_the_mistake(config: Path, old: str, new: str, message: str) -> None:
    change(config, old, new)
    with pytest.raises(UsageError, match=message):
        load_settings("dev", config)


def test_an_unknown_environment_is_refused() -> None:
    with pytest.raises(UsageError, match="no settings file for the environment 'test'"):
        load_settings("test")


def test_an_area_name_cannot_change_a_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRP_AREA", "../prod")
    with pytest.raises(UsageError, match="CRP_AREA may only contain"):
        load_settings("dev")


def test_two_areas_share_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    main = load_settings("dev")
    monkeypatch.setenv("CRP_AREA", "smoke")
    smoke = load_settings("dev")
    assert main.storage.files != smoke.storage.files
    assert main.storage.kafka != smoke.storage.kafka
    assert main.folders.work != smoke.folders.work
    assert main.folders.export != smoke.folders.export
    assert main.kafka.performance_topic != smoke.kafka.performance_topic


def test_real_data_never_goes_through_local_files() -> None:
    settings = load_settings("prod")
    with pytest.raises(UsageError, match="--source files is not allowed in prod"):
        Context(settings, "run-1", (2007,), source="files")


@pytest.mark.parametrize("vintages", [(), (2008,), (2007, 1999)])
def test_only_the_vintages_of_the_settings_can_run(vintages: tuple[int, ...]) -> None:
    with pytest.raises(UsageError, match="Unknown vintages"):
        Context(load_settings("dev"), "run-1", vintages, source="files")


@pytest.mark.parametrize("run_id", ["", "ab", "a b c", "x" * 101, "run;drop"])
def test_a_run_identifier_has_plain_characters_only(run_id: str) -> None:
    with pytest.raises(UsageError, match="A run identifier has 3 to 100"):
        Context(load_settings("dev"), run_id, (2007,), source="files")


def test_an_airflow_run_identifier_is_accepted() -> None:
    settings = dataclasses.replace(load_settings("dev"))
    assert Context(settings, "manual__2026-12-31T00:00:00+00:00", (2007,)).source == "kafka"
