"""Settings of one environment, read from config/<environment>.yaml and checked before any step starts."""

import dataclasses
import os
import re
import types
import typing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from crp.common.errors import UsageError

ENVIRONMENTS = ("dev", "ci", "prod")
REPOSITORY = Path(os.environ.get("CRP_ROOT", Path(__file__).resolve().parents[3]))
CONFIG_FOLDER = REPOSITORY / "config"

_VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)(?::-([^}]*))?\}")
_AREA = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


@dataclass(frozen=True)
class Limits:
    low_observations: int
    public_min_loans: int
    loss_parts_tolerance: Decimal
    status_jump_share: Decimal


@dataclass(frozen=True)
class Periods:
    covid_start: date
    covid_end: date
    assistance_plan_start: date


@dataclass(frozen=True)
class Segments:
    ltv_limit: int
    fico_middle: int
    fico_high: int


@dataclass(frozen=True)
class SourceFiles:
    origination: str
    performance: str
    mortgage_rate: str


@dataclass(frozen=True)
class Bls:
    url: str
    first_year: int
    last_year: int


@dataclass(frozen=True)
class StorageRoots:
    files: str
    kafka: str
    s3_endpoint: str


@dataclass(frozen=True)
class Folders:
    export: Path
    work: Path


@dataclass(frozen=True)
class Kafka:
    bootstrap_servers: str
    origination_topic: str
    performance_topic: str


@dataclass(frozen=True)
class SparkSettings:
    master: str
    driver_memory: str
    shuffle_partitions: int


@dataclass(frozen=True)
class Settings:
    environment: str
    allow_source_files: bool
    release: str
    data_cut_off: date
    vintages: tuple[int, ...]
    limits: Limits
    periods: Periods
    segments: Segments
    comparison_age: int
    expected_loans: dict[int, int]
    source_files: SourceFiles
    bls: Bls
    storage: StorageRoots
    folders: Folders
    kafka: Kafka
    spark: SparkSettings
    retry_waits_seconds: tuple[int, ...]

    def __post_init__(self) -> None:
        missing = [vintage for vintage in self.vintages if self.expected_loans.get(vintage, 0) < 1]
        if missing:
            raise UsageError(f"expected_loans needs a number above 0 for the vintages {missing}")
        if not 0 < self.limits.public_min_loans <= self.limits.low_observations:
            raise UsageError("public_min_loans must be above 0 and not above low_observations")
        if self.periods.covid_start > self.periods.covid_end:
            raise UsageError("covid_start is after covid_end")
        if not self.segments.fico_middle < self.segments.fico_high:
            raise UsageError("fico_middle must be below fico_high")


def load_settings(environment: str, folder: Path = CONFIG_FOLDER) -> Settings:
    """Read, expand and check the settings of one environment."""
    path = folder / f"{environment}.yaml"
    if environment not in ENVIRONMENTS or not path.is_file():
        raise UsageError(f"There is no settings file for the environment {environment!r}")
    settings = _build(Settings, _expand(read_yaml(path)), path.name)
    if settings.environment != environment:
        raise UsageError(f"{path.name} says environment {settings.environment!r}")
    return settings


def read_yaml(path: Path) -> Any:
    """Read one YAML file of the config folder."""
    with path.open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def _expand(value: Any) -> Any:
    """Replace ${NAME:-default} in every text."""
    if isinstance(value, dict):
        return {key: _expand(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand(item) for item in value]
    if isinstance(value, str):
        return _VARIABLE.sub(_variable, value)
    return value


def _variable(match: re.Match[str]) -> str:
    name, default = match.groups()
    value = os.environ.get(name) or default
    if value is None:
        raise UsageError(f"The environment variable {name} is not set")
    # The area is part of folder, bucket and topic names, so only plain characters are allowed.
    if name == "CRP_AREA" and not _AREA.fullmatch(value):
        raise UsageError("CRP_AREA may only contain a-z, 0-9 and -, at most 41 characters")
    return value


def _build(wanted: Any, value: Any, place: str) -> Any:
    """Turn YAML values into the wanted type. A missing, unknown or wrong entry stops the run with its place."""
    if dataclasses.is_dataclass(wanted):
        return _build_section(wanted, value, place)
    origin, arguments = typing.get_origin(wanted), typing.get_args(wanted)
    if origin is tuple and isinstance(value, list):
        return tuple(_build(arguments[0], item, f"{place}[{i}]") for i, item in enumerate(value))
    if origin is dict and isinstance(value, dict):
        return {_build(arguments[0], k, place): _build(arguments[1], v, f"{place}.{k}") for k, v in value.items()}
    if wanted is Decimal and isinstance(value, int | float) and not isinstance(value, bool):
        return Decimal(str(value))
    if wanted is Path and isinstance(value, str):
        return Path(value).expanduser()
    if isinstance(wanted, type) and not isinstance(origin, types.GenericAlias) and type(value) is wanted:
        return str(Path(value).expanduser()) if wanted is str and value.startswith("~") else value
    raise UsageError(f"{place}: expected {getattr(wanted, '__name__', wanted)}, found {type(value).__name__}")


def _build_section(wanted: Any, value: Any, place: str) -> Any:
    if not isinstance(value, dict):
        raise UsageError(f"{place}: expected a section with named entries")
    fields = {field.name: field.type for field in dataclasses.fields(wanted)}
    unknown, missing = sorted(set(value) - set(fields)), sorted(set(fields) - set(value))
    if unknown or missing:
        raise UsageError(f"{place}: unknown entries {unknown}, missing entries {missing}")
    return wanted(**{name: _build(kind, value[name], f"{place}.{name}") for name, kind in fields.items()})
