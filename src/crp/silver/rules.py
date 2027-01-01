"""The data quality rules of config/dq_rules.yaml (build specification §7.4)."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any

from pyspark.sql import Column
from pyspark.sql import functions as F

from crp.common.settings import CONFIG_FOLDER, read_yaml

SEVERITIES = ("ERROR", "WARN", "INFO")
NO_SEVERITY = "NONE"


@dataclass(frozen=True)
class Rule:
    rule_id: str
    tag: str
    table: str
    severity: str
    action: str
    reference: str
    limit: Any = None


@cache
def load_rules() -> tuple[Rule, ...]:
    """Return all rules in the order of their tags."""
    return tuple(Rule(**entry) for entry in read_yaml(CONFIG_FOLDER / "dq_rules.yaml"))


def find_rule(tag: str) -> Rule:
    return next(rule for rule in load_rules() if rule.tag == tag)


def tag_rules(kind: str) -> list[Rule]:
    """Return the rules that put a tag on the rows of this table."""
    return [rule for rule in load_rules() if rule.action == "tag" and rule.table in (kind, "both")]


def error_tags(kind: str, conditions: Mapping[str, Column]) -> Column:
    """Return the list of tags in rule order, [] for a clean row. A condition that is null is not violated."""
    return F.array_compact(F.array(*(F.when(conditions[rule.tag], F.lit(rule.tag)) for rule in tag_rules(kind))))


def max_severity(kind: str) -> Column:
    """Return the highest severity of the tags in the column error_tags."""
    tags = {severity: [F.lit(r.tag) for r in tag_rules(kind) if r.severity == severity] for severity in SEVERITIES}
    found = (
        F.when(F.arrays_overlap("error_tags", F.array(*names)), F.lit(severity)) for severity, names in tags.items()
    )
    return F.coalesce(*found, F.lit(NO_SEVERITY))
