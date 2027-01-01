"""Check 2: every planted error gets exactly its tags, its quarantine rules or its rejection. All other rows get []."""

from collections import defaultdict
from collections.abc import Iterator

from crp.common.errors import CheckFailed
from crp.verify.outcome import Part, compared, expect, not_built
from crp.verify.scenario import Rejection, Scenario

# The changed file and the bad file.
REJECTIONS = 2
SILVER_TABLES = ("silver.loan_origination", "silver.loan_performance")

# Section 7.4 of the build specification. Tags of quarantined rows never reach a Silver table.
_ERRORS = (
    "INVALID_LOAN_ID LTV_OUT_OF_RANGE RATE_INVALID UPB_NEGATIVE UPB_ZERO_ACTIVE STATUS_NOT_LISTED EXIT_CODE_NOT_LISTED "
    "CATEGORY_MISMATCH TERM_DATE_MISMATCH CLTV_BELOW_LTV UPB_PARTS_MISMATCH LOSS_MISSING_UNEXPLAINED"
).split()
_WARNINGS = (
    "LOSS_SIGN_UNUSUAL PLAN_BEFORE_2014 LOSS_WRONG_CODE LOSS_PARTS_MISMATCH EXIT_DATE_DIFF STATUS_JUMP ROW_AFTER_EXIT "
    "MONTH_GAP LATE_ENTRY MI_EXPECTED"
).split()


def check(scenario: Scenario) -> Iterator[Part]:
    for rejection in scenario.rejections:
        yield from rejected(rejection)
    done = len(scenario.rejections)
    yield expect("both wrong files were tried", done == REJECTIONS, f"{done} of {REJECTIONS}. {scenario.why_not()}")
    if not scenario.can_run("build-silver"):
        yield not_built("tags and quarantine", ["build-silver"])
        return
    rows = [row for table in SILVER_TABLES for row in scenario.table("first", table)]
    quarantine = scenario.table("first", "silver.quarantine")
    yield compare_rows(scenario.data.expected, rows, quarantine)
    yield compare_severity(rows)


def rejected(rejection: Rejection) -> Iterator[Part]:
    command = rejection.command
    named = rejection.file in command.error and rejection.reason_word in command.error
    yield expect(
        f"{rejection.case}: rejected with exit code {CheckFailed.exit_code}",
        command.exit_code == CheckFailed.exit_code,
        f"exit code {command.exit_code}: {command.error}",
    )
    yield expect(f"{rejection.case}: the message names the file and the reason", named, command.error)
    sent = rejection.messages_after - rejection.messages_before
    yield expect(f"{rejection.case}: nothing was sent", sent == 0, f"{sent:,} messages were sent")


def compare_rows(expected: dict, rows: list[dict], quarantine: list[dict]) -> Part:
    """Compare every line of the six files. A line must be in Silver or in quarantine, never in both or in none."""
    # A null instead of an empty list is a difference too.
    tags = {
        (row["source_file"], row["line_no"]): ["null"] if row["error_tags"] is None else row["error_tags"]
        for row in rows
    }
    rules = defaultdict(set)
    for row in quarantine:
        rules[row["source_file"], row["line_no"]].add(row["rule_id"])
    planted = {(row["source_file"], row["line_no"]): row for row in expected["rows"]}

    differences, total = [], 0
    for file, facts in expected["files"].items():
        for line_no in range(1, facts["lines"] + 1):
            total += 1
            row = planted.get((file, line_no), {"case": "clean row", "error_tags": [], "quarantine": []})
            wanted_rules = {entry["rule_id"] for entry in row["quarantine"]}
            wanted = _describe(None if wanted_rules else row["error_tags"], wanted_rules)
            found = _describe(tags.get((file, line_no)), rules.get((file, line_no), set()))
            if wanted != found:
                differences.append(f"{file}:{line_no} ({row['case']}): expected {wanted}, found {found}")
    known = {(file, number) for file, facts in expected["files"].items() for number in range(1, facts["lines"] + 1)}
    unknown = [key for key in (*tags, *rules) if key not in known]
    differences += [f"{file}:{line_no}: this line is not in the source file" for file, line_no in unknown]
    return compared("rows with exactly the expected tags or quarantine rules", total, differences)


def _describe(tags: list[str] | None, rules: set[str]) -> str:
    places = []
    if tags is not None:
        places.append(f"Silver [{', '.join(tags)}]")
    if rules:
        places.append(f"quarantine {', '.join(sorted(rules))}")
    return " and ".join(places) or "nowhere"


def compare_severity(rows: list[dict]) -> Part:
    differences = []
    for row in rows:
        tags = set(row["error_tags"] or [])
        worst = "ERROR" if tags & set(_ERRORS) else "WARN" if tags & set(_WARNINGS) else "INFO" if tags else "NONE"
        if row["max_severity"] != worst:
            place = f"{row['source_file']}:{row['line_no']}"
            differences.append(f"{place}: max_severity is {row['max_severity']}, expected {worst}")
    return compared("rows with the right max_severity", len(rows), differences)
