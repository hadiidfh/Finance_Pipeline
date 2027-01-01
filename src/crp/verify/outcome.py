"""What a check reports: a status, the numbers behind it, and every difference with its place."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from crp.common.masking import mask

MAX_DIFFERENCES = 10


class Status(StrEnum):
    PASS = "PASS"  # noqa: S105 - not a password
    FAIL = "FAIL"
    NOT_BUILT = "NOT BUILT"
    NOT_RUN = "NOT RUN"


# The worst part decides the status of the whole check, so a check that is only half built is never PASS.
_WORST_FIRST = (Status.FAIL, Status.NOT_BUILT, Status.NOT_RUN, Status.PASS)


@dataclass(frozen=True)
class Part:
    """One comparison inside a check."""

    status: Status
    text: str
    differences: tuple[str, ...] = ()


def compared(what: str, total: int, differences: Iterable[str] = ()) -> Part:
    """Report a comparison of `total` items. Without any item, nothing is proven, so that is a failure."""
    found = tuple(differences)
    if total == 0 and not found:
        return Part(Status.FAIL, f"{what}: nothing to compare")
    if found:
        return Part(Status.FAIL, f"{what}: {len(found):,} differences in {total:,}", found)
    return Part(Status.PASS, f"{what}: {total:,} of {total:,}")


def expect(what: str, passed: bool, otherwise: str) -> Part:
    """Report one yes-or-no fact. `otherwise` says what was found instead."""
    return Part(Status.PASS, what) if passed else Part(Status.FAIL, what, (otherwise,))


def failed(what: str, reason: str) -> Part:
    return Part(Status.FAIL, what, (reason,))


def not_built(what: str, steps: Sequence[str]) -> Part:
    return Part(Status.NOT_BUILT, f"{what}: waits for {', '.join(steps)}")


def not_run(what: str, reason: str) -> Part:
    return Part(Status.NOT_RUN, f"{what}: {reason}")


@dataclass
class CheckResult:
    number: int
    title: str
    parts: list[Part] = field(default_factory=list)

    @property
    def status(self) -> Status:
        found = {part.status for part in self.parts}
        return next((status for status in _WORST_FIRST if status in found), Status.FAIL)

    def lines(self) -> list[str]:
        """Return the text for people. Everything is masked, because a message of a failed step can quote data."""
        lines = [f"{self.number:>2} {self.title:<20} {self.status}"]
        for part in self.parts:
            lines.append(f"     {part.status.lower():<9} {part.text}")
            lines += [f"               - {text}" for text in part.differences[:MAX_DIFFERENCES]]
            if len(part.differences) > MAX_DIFFERENCES:
                lines.append(f"               - and {len(part.differences) - MAX_DIFFERENCES:,} more")
        return [mask(line) for line in lines]
