"""Compare two totals that must be equal, and keep both sides in ops.reconciliation_result (Technical Design §6.11)."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from crp.checks.check import BLOCK, Check
from crp.checks.records import RECONCILIATION, add_records
from crp.common.context import Context

Number = int | Decimal | None


@dataclass(frozen=True)
class Comparison:
    """One pair of totals. `item` names what is compared: a file, an exit code or a group."""

    control: str
    name: str
    vintage: int | None
    item: str
    left_name: str
    left: Number
    right_name: str
    right: Number

    @property
    def passed(self) -> bool:
        """A missing side counts as different: a total that could not be found is not a match."""
        return self.left is not None and self.right is not None and self.left == self.right

    def record(self) -> dict[str, object]:
        left, right = (None if value is None else Decimal(value) for value in (self.left, self.right))
        return {
            "control": self.control,
            "name": self.name,
            "vintage": self.vintage,
            "item": self.item,
            "left_name": self.left_name,
            "left_value": left,
            "right_name": self.right_name,
            "right_value": right,
            "difference": None if left is None or right is None else left - right,
            "tolerance": Decimal(0),
            "passed": self.passed,
        }


def compare(ctx: Context, check: str, rule: str, comparisons: Iterable[Comparison]) -> Check:
    """Store all comparisons and return one blocking check. The totals stay in ops, the text names the places."""
    comparisons = list(comparisons)
    add_records(ctx, RECONCILIATION, [comparison.record() for comparison in comparisons])
    wrong = [comparison for comparison in comparisons if not comparison.passed]
    places = ", ".join(f"{c.name} for {c.vintage or 'all vintages'} {c.item}" for c in wrong[:3])
    detail = f"{len(comparisons) - len(wrong)} of {len(comparisons)} comparisons are equal"
    if wrong:
        detail += f". Different: {places}. Both sides are in ops.reconciliation_result"
    # Without anything to compare, nothing is proven.
    passed = bool(comparisons) and not wrong
    return Check(check, rule, BLOCK, passed, detail, failed=len(wrong), checked=len(comparisons))
