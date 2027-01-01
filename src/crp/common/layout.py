"""The published layout of the loan files, read from config/columns.yaml."""

from dataclasses import dataclass
from functools import cache

from crp.common.errors import UsageError
from crp.common.settings import CONFIG_FOLDER, read_yaml

KINDS = ("origination", "performance")
_TYPES = ("text", "int", "money", "rate", "month")


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    missing_code: str | None = None
    silver_name: str = ""
    leave_out: bool = False

    def __post_init__(self) -> None:
        if self.type not in _TYPES:
            raise UsageError(f"columns.yaml: column {self.name} has the unknown type {self.type!r}")
        if not self.silver_name:
            object.__setattr__(self, "silver_name", self.name)


@cache
def load_layout() -> dict[str, tuple[Column, ...]]:
    """Return the columns of each file kind, in the order of the file."""
    content = read_yaml(CONFIG_FOLDER / "columns.yaml")
    return {kind: tuple(Column(**entry) for entry in content[kind]) for kind in KINDS}


def field_position(kind: str, name: str) -> int:
    """Return the position of a column, counted from 0."""
    return [column.name for column in load_layout()[kind]].index(name)
