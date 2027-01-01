"""One row of a measure, as the public filter and its proof see it. The grains are in crp.gold.grains."""

from decimal import Decimal
from typing import NamedTuple


class RowId(NamedTuple):
    table: str
    grain: tuple
    measure: str


class AggRow(NamedTuple):
    table: str
    grain: tuple
    measure: str
    measure_type: str
    numerator: Decimal | None
    denominator: Decimal | None
    loans_behind: int | None
    value: Decimal | None
    is_hidden: bool = False

    @property
    def row_id(self) -> RowId:
        return RowId(self.table, self.grain, self.measure)
