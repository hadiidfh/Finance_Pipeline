"""The public tables in Spark: what the filter hides is empty, everything else is unchanged (BRL-18, AC-36)."""

import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from pyspark.sql import Row, SparkSession

import made_up_gold
from conftest import context_in
from crp.checks.records import DQ_RESULT
from crp.common.context import Context
from crp.common.errors import CheckFailed
from crp.export import build_public
from crp.export.hidden_values import choose_hidden, without_early_months
from crp.gold import sql_files
from crp.gold.grains import MEASURES

HIDDEN_KINDS = ("rate", "total", "average", "severity")
NAMES = {"measure", "measure_type", "is_hidden", "age_complete", "run_id", "release", "data_cut_off"}
DOLLARS = {"numerator", "denominator"}


def content(ctx: Context, table: str) -> list[Row]:
    return sorted(ctx.tables.read(f"gold.{table}").collect(), key=repr)


@pytest.fixture(scope="module")
def private() -> dict[str, tuple[int, list[Row]]]:
    """Version and content of the private tables before build-public."""
    return {}


@pytest.fixture(scope="module")
def published(
    spark: SparkSession, tmp_path_factory: pytest.TempPathFactory, private: dict[str, tuple[int, list[Row]]]
) -> Context:
    ctx = context_in(tmp_path_factory.mktemp("published"))
    made_up_gold.write_measures(ctx)
    private.update({table: (ctx.tables.version(f"gold.{table}"), content(ctx, table)) for table in MEASURES})
    build_public.run(ctx)
    return ctx


@pytest.fixture
def copy(published: Context, tmp_path: Path, forget_tables: None) -> Context:
    """The same tables in a storage that the test may damage."""
    ctx = context_in(tmp_path / "copy")
    shutil.copytree(published.storage.root, ctx.storage.root)
    return ctx


def pairs(ctx: Context, table: str) -> list[tuple[dict, dict]]:
    """Every private row with its public row. The first month has too few loans and is not public."""
    keys = [*MEASURES[table], "measure"]
    public = {tuple(row[key] for key in keys): row.asDict() for row in content(ctx, f"pub_{table[4:]}")}
    early = made_up_gold.EARLY_MONTH
    private_rows = [row for row in content(ctx, table) if "month_key" not in row or row["month_key"] != early]
    assert len(public) == len(private_rows)
    return [(row.asDict(), public[tuple(row[key] for key in keys)]) for row in private_rows]


@pytest.mark.tc(36)
@pytest.mark.parametrize("kind", HIDDEN_KINDS)
def test_9_loans_are_hidden_and_10_are_shown(published: Context, kind: str) -> None:
    rows = [pair for table in MEASURES for pair in pairs(published, table) if pair[0]["measure_type"] == kind]
    nine = [public["is_hidden"] for private, public in rows if private["loans_behind"] == 9]
    ten = [public["is_hidden"] for private, public in rows if private["loans_behind"] == 10]
    none = [public["is_hidden"] for private, public in rows if private["loans_behind"] == 0]
    assert nine
    assert all(nine)
    # Some values from 10 loans are hidden too, because they would give a smaller one away.
    assert False in ten
    if kind != "rate":
        assert not any(none)


@pytest.mark.tc(36)
@pytest.mark.tc(26)
@pytest.mark.parametrize("table", MEASURES)
def test_hidden_rows_are_empty_and_the_others_are_unchanged(published: Context, table: str) -> None:
    for private, public in pairs(published, table):
        if public["is_hidden"]:
            filled = {name for name, value in public.items() if value is not None}
            assert filled == {*MEASURES[table], *NAMES} & public.keys()
            continue
        is_balance_rate = private["measure"] in ("rate_30_plus_balance", "rate_90_plus_balance")
        empty = dict.fromkeys(DOLLARS) if is_balance_rate else {}
        assert public == private | empty | {"is_hidden": False}


@pytest.mark.tc(36)
def test_counts_and_economic_values_are_always_shown(published: Context) -> None:
    rows = [row for table in MEASURES for row in content(published, f"pub_{table[4:]}")]
    shown = [row for row in rows if row["measure_type"] in ("count", "economic")]
    assert {row["measure_type"] for row in shown} == {"count", "economic"}
    assert not any(row["is_hidden"] for row in shown)


@pytest.mark.tc(36)
@pytest.mark.parametrize("table", ["delinquency_month", "state_month"])
def test_the_months_start_when_enough_loans_are_active(published: Context, table: str) -> None:
    private, public = (
        {row["month_key"] for row in content(published, f"{version}_{table}")} for version in ("agg", "pub")
    )
    assert private - public == {made_up_gold.EARLY_MONTH}
    assert len(public) == made_up_gold.SHAPE.months


@pytest.mark.parametrize("table", MEASURES)
def test_public_columns_have_the_types_of_the_private_ones(published: Context, table: str) -> None:
    private, public = (dict(published.tables.read(f"gold.{name}").dtypes) for name in (table, f"pub_{table[4:]}"))
    assert public == private | {"is_hidden": "boolean"}


@pytest.mark.tc(36)
def test_private_tables_are_unchanged(published: Context, private: dict[str, tuple[int, list[Row]]]) -> None:
    after = {table: (published.tables.version(f"gold.{table}"), content(published, table)) for table in MEASURES}
    assert after == private


def test_the_result_is_stored_with_the_number_of_hidden_rows(published: Context) -> None:
    results = published.tables.read(DQ_RESULT).collect()
    proof = [row for row in results if row["name"] == "dq_public_values"]
    assert [(row["passed"], row["severity"], row["failed"]) for row in proof] == [(True, "block", 0)]
    counts = {row["table_name"]: row["failed"] for row in results if row["kind"] == "count"}
    hidden = {
        f"gold.pub_{table[4:]}": sum(row["is_hidden"] for row in content(published, f"pub_{table[4:]}"))
        for table in MEASURES
    }
    assert counts == hidden
    assert sum(hidden.values()) > 100


# ---- A mistake in the SQL is found by the proof ----


class Mistake(NamedTuple):
    table: str
    old: str
    new: str
    finding: str


# The proof stops at the first kind of problem, so each group holds mistakes that it finds together.
MISTAKES = {
    "the first month is public": [
        Mistake(
            f"{table}_month",
            "    LEFT SEMI JOIN public_months AS months ON agg.month_key = months.month_key\n",
            "",
            f"^agg_{table}_month .*2006-12-01.* fewer than 10 loans were active",
        )
        for table in ("delinquency", "state")
    ],
    "rows are missing": [
        Mistake(
            "forbearance_year", "FROM marked", "FROM marked WHERE NOT is_hidden", "^agg_forbearance_year .* missing"
        ),
    ],
    "numbers are left": [
        Mistake(
            "loss_segment", "IF(is_hidden, NULL, numerator)", "numerator", "^agg_loss_segment .* total_loss: wrong"
        ),
        Mistake("state_month", "IF(is_hidden, NULL, value)", "value", "^agg_state_month .* wrong"),
        Mistake("delinquency_month", "is_hidden OR is_balance_rate", "is_hidden", "^agg_del.*_plus_balance: wrong"),
    ],
    "the wrong rows are hidden": [
        Mistake("exit", "hidden.measure IS NOT NULL", "TRUE", "^agg_exit .* must be shown"),
        Mistake(
            "default_curve",
            "hidden.measure IS NOT NULL",
            "hidden.measure IS NOT NULL AND agg.segment_key <> 7",
            r"^agg_default_curve \(\d+, 7,",
        ),
    ],
    "another column is wrong": [
        Mistake(
            "default_curve",
            "IF(is_hidden, NULL, unresolved_defaults)",
            "unresolved_defaults",
            r"^pub_default_curve: \d+ rows have a wrong unresolved_defaults",
        ),
        Mistake(
            "loss_segment",
            "IF(is_hidden, NULL, low_observations)",
            "IF(is_hidden, NULL, FALSE)",
            r"^pub_loss_segment: \d+ rows have a wrong low_observations",
        ),
        Mistake("exit", "    run_id,\n", "", "^pub_exit: columns missing or added: run_id"),
    ],
}


@pytest.fixture
def make_mistakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[list[Mistake]], None]:
    """Use a changed copy of the SQL files."""

    def make(mistakes: list[Mistake]) -> None:
        shutil.copytree(sql_files.SQL_FOLDER, tmp_path / "sql")
        for mistake in mistakes:
            path = tmp_path / "sql" / "public" / f"pub_{mistake.table}.sql"
            text = path.read_text(encoding="utf-8")
            assert mistake.old in text
            path.write_text(text.replace(mistake.old, mistake.new), encoding="utf-8")
        monkeypatch.setattr(sql_files, "SQL_FOLDER", tmp_path / "sql")

    return make


@pytest.mark.tc(36)
@pytest.mark.parametrize("group", MISTAKES)
def test_a_mistake_in_the_sql_is_found(
    copy: Context, make_mistakes: Callable[[list[Mistake]], None], group: str
) -> None:
    make_mistakes(MISTAKES[group])
    limit = copy.settings.limits.public_min_loans
    shared = without_early_months(made_up_gold.measures(), limit)
    for mistake in MISTAKES[group]:
        build_public._write_public_table(copy, f"agg_{mistake.table}", shared, choose_hidden(shared, limit))
    findings = build_public.find_leaks(copy)
    not_found = [mistake for mistake in MISTAKES[group] if not any(re.search(mistake.finding, f) for f in findings)]
    assert not_found == []


@pytest.mark.tc(36)
def test_a_finding_is_stored_and_stops_the_run(copy: Context, make_mistakes: Callable[[list[Mistake]], None]) -> None:
    make_mistakes(MISTAKES["numbers are left"])
    with pytest.raises(CheckFailed, match=r"dq_public_values: \d+ problems: agg_"):
        build_public.run(copy)
    last = copy.tables.read(DQ_RESULT).where("name = 'dq_public_values'").orderBy("recorded_at").collect()[-1]
    assert (last["passed"], last["severity"]) == (False, "block")
    assert last["failed"] > 100
