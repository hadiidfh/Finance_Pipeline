"""Check 3: nothing is lost between the file, the messages, Bronze, Silver, quarantine and the losses in Gold."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from decimal import Decimal

from crp.verify.check_rows import SILVER_TABLES
from crp.verify.made_up_data import MadeUpData, load_tool
from crp.verify.outcome import Part, compared, expect, not_built
from crp.verify.scenario import Scenario
from crp.verify.totals import compare_totals, control_totals_of

BRONZE_TABLES = ("bronze.loan_origination_raw", "bronze.loan_performance_raw")
# Position of the fields in a performance line, counted from 0.
_EXIT_CODE, _ACTUAL_LOSS = 8, 21
LOSS_CODES = ("02", "03", "09", "15")


def check(scenario: Scenario) -> Iterator[Part]:
    data = scenario.data
    bronze = [row for table in BRONZE_TABLES for row in scenario.table("first", table)]
    lines = sum(len(data.lines(file)) for file in data.expected["files"])
    sent = scenario.messages_of_first_run
    yield expect(f"lines in the files = messages: {lines:,} = {sent:,}", lines == sent, "the numbers differ")
    yield compare_manifest(data, scenario.table("first", "ops.source_manifest"))
    yield compare_bronze(data, bronze)

    if scenario.can_run("build-silver"):
        silver = [row for table in SILVER_TABLES for row in scenario.table("first", table)]
        quarantine = scenario.table("first", "silver.quarantine")
        yield compare_places(bronze, silver, quarantine)
        performance = scenario.table("first", "silver.loan_performance")
        yield compare_loss_with_source(data, performance, quarantine)
        if scenario.can_run("build-facts"):
            yield compare_loss_with_gold(performance, scenario.table("first", "gold.fact_loss"))
    if waiting := [step for step in ("build-silver", "build-facts") if not scenario.can_run(step)]:
        yield not_built("Bronze to Silver to fact_loss", waiting)

    if scenario.can_run("build-measures"):
        scenario.need("clean")
        yield compare_totals(
            control_totals_of(scenario.home / "files-clean", scenario.areas["clean"].settings), scenario.clean_totals
        )
    else:
        yield not_built("control totals on a copy without planted errors", ["build-measures"])


def compare_manifest(data: MadeUpData, manifest: list[dict]) -> Part:
    messages = Counter()
    for row in manifest:
        if row["run_id"] == "verify-first" and row["status"] == "sent":
            messages[row["source_file"]] += row["messages_sent"]
    differences = [
        f"{file}: {facts['lines']:,} lines, but the manifest has {messages[file]:,} messages"
        for file, facts in data.expected["files"].items()
        if messages[file] != facts["lines"]
    ]
    return compared("files with all messages in ops.source_manifest", len(data.expected["files"]), differences)


def compare_bronze(data: MadeUpData, bronze: list[dict]) -> Part:
    """Every line is in Bronze once, under its own number and unchanged."""
    stored = defaultdict(list)
    for row in bronze:
        stored[row["source_file"], row["line_no"]].append(row["raw_line"])
    total, differences = 0, []
    for file in data.expected["files"]:
        for line_no, line in enumerate(data.lines(file), start=1):
            total += 1
            copies = stored.pop((file, line_no), [])
            if copies != [line]:
                problem = f"{len(copies)} rows" if len(copies) != 1 else "another text"
                differences.append(f"{file}:{line_no}: {problem} in Bronze")
    differences += [f"{file}:{line_no}: in Bronze, but not in the file" for file, line_no in stored]
    return compared("lines stored once and unchanged in Bronze", total, differences)


def compare_places(bronze: list[dict], silver: list[dict], quarantine: list[dict]) -> Part:
    """Bronze rows = Silver rows + distinct quarantined records, line by line."""
    places = Counter((row["source_file"], row["line_no"]) for row in silver)
    places.update({(row["source_file"], row["line_no"]) for row in quarantine})
    differences = [
        f"{row['source_file']}:{row['line_no']}: {places[row['source_file'], row['line_no']]} places after Bronze"
        for row in bronze
        if places[row["source_file"], row["line_no"]] != 1
    ]
    extra = places.keys() - {(row["source_file"], row["line_no"]) for row in bronze}
    differences += [f"{file}:{line_no}: not in Bronze" for file, line_no in sorted(extra)]
    in_quarantine = len({(row["source_file"], row["line_no"]) for row in quarantine})
    what = f"Bronze rows = {len(silver):,} Silver rows + {in_quarantine:,} quarantined records"
    return compared(what, len(bronze), differences)


def compare_loss_with_source(data: MadeUpData, performance: list[dict], quarantine: list[dict]) -> Part:
    stored: dict[tuple[int, str], Decimal] = defaultdict(Decimal)
    for row in performance:
        if row["actual_loss"] is not None:
            stored[row["vintage"], row["exit_code"] or "none"] += row["actual_loss"]
    for row in {row["record_key"]: row for row in quarantine}.values():
        fields = row["raw_line"].split("|")
        if row["source_file"].startswith("sample_perf") and fields[_ACTUAL_LOSS]:
            stored[row["vintage"], fields[_EXIT_CODE] or "none"] += Decimal(fields[_ACTUAL_LOSS])

    source: dict[tuple[int, str], Decimal] = {}
    tool = load_tool("control_totals")
    for file, facts in data.expected["files"].items():
        if facts["kind"] == "performance":
            with (data.folder / file).open("rb") as lines:
                totals = tool.count_performance(lines)["actual_loss_by_exit_code"]
            source |= {(facts["vintage"], code): Decimal(total) for code, total in totals.items()}
    return _compare_losses("exit codes with the same loss in the source and in Silver + quarantine", source, stored)


def compare_loss_with_gold(performance: list[dict], fact_loss: list[dict]) -> Part:
    silver, gold = defaultdict(Decimal), defaultdict(Decimal)
    for row in performance:
        if row["actual_loss"] is not None and row["exit_code"] in LOSS_CODES:
            silver[row["vintage"], row["exit_code"]] += row["actual_loss"]
    for row in fact_loss:
        gold[row["vintage"], row["exit_code"]] += row["actual_loss"]
    return _compare_losses("exit codes with the same loss in Silver and in fact_loss", silver, gold)


def _compare_losses(what: str, left: dict, right: dict) -> Part:
    codes = sorted(left.keys() | right.keys())
    differences = [
        f"vintage {vintage}, exit code {code}: {left.get((vintage, code), 0):,.2f} and "
        f"{right.get((vintage, code), 0):,.2f} dollars"
        for vintage, code in codes
        if left.get((vintage, code)) != right.get((vintage, code))
    ]
    return compared(what, len(codes), differences)
