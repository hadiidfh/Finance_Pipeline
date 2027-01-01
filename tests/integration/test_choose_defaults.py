"""tools/choose_defaults.py: the form for the owner's hand check."""

import csv
from collections import Counter
from pathlib import Path

import pytest

import choose_defaults
from crp.common.context import Context
from crp.common.settings import REPOSITORY


def test_the_form_has_20_defaults_from_all_vintages_and_no_results(
    built: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(choose_defaults, "Context", lambda *_, **__: built)
    for name in ("one.csv", "two.csv"):
        assert choose_defaults.main(["--source", "files", "--out", str(tmp_path / name)]) == 0
    assert (tmp_path / "one.csv").read_bytes() == (tmp_path / "two.csv").read_bytes()
    with (tmp_path / "one.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    loans = {row["loan_id"] for row in rows}
    assert len(rows) == len(loans) == 20
    # The vintages take turns until one of them has no default left.
    counts = Counter(row["vintage"] for row in rows)
    assert counts.keys() == {"2007", "2015", "2020"}
    assert all(row["default_month"] and row["outcome"] for row in rows)
    assert {row[name] for row in rows for name in choose_defaults.BY_HAND} == {""}
    printed = capsys.readouterr().out
    assert not any(loan in printed for loan in loans)


@pytest.mark.parametrize("place", [REPOSITORY / "form.csv", Path(__file__)])
def test_the_form_is_never_in_the_repository_and_never_replaced(
    place: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        choose_defaults.main(["--out", str(place)])
    assert "outside the repository" in capsys.readouterr().err
    (tmp_path / "form.csv").write_text("my results", encoding="utf-8")
    with pytest.raises(SystemExit):
        choose_defaults.main(["--out", str(tmp_path / "form.csv")])
    assert (tmp_path / "form.csv").read_text(encoding="utf-8") == "my results"
