"""A folder is replaced as a whole or not at all, also when the computer stops in the middle (TSK-12)."""

from pathlib import Path

import pytest

from crp.export.replace_folder import replace_folder


@pytest.fixture
def target(tmp_path: Path) -> Path:
    fill(tmp_path / "export", "old")
    return tmp_path / "export"


def fill(folder: Path, text: str) -> None:
    for part in ("private", "public"):
        (folder / part).mkdir(parents=True)
        (folder / part / "table.parquet").write_text(text)


def content(folder: Path) -> list[str]:
    return [path.read_text() for path in sorted(folder.rglob("*.parquet"))]


def replace(target: Path, text: str = "new") -> None:
    with replace_folder(target) as folder:
        fill(folder, text)


def test_the_new_files_take_the_place_of_the_old_ones(target: Path) -> None:
    replace(target)
    assert content(target) == ["new", "new"]
    assert [path.name for path in target.parent.iterdir()] == ["export"]


def test_the_first_export_needs_no_old_folder(tmp_path: Path) -> None:
    replace(tmp_path / "area" / "export")
    assert content(tmp_path / "area" / "export") == ["new", "new"]


def test_the_old_files_stay_visible_until_the_end(target: Path) -> None:
    with replace_folder(target) as folder:
        fill(folder, "new")
        assert content(target) == ["old", "old"]


@pytest.mark.tc(20)
def test_an_error_while_writing_keeps_the_old_files(target: Path) -> None:
    with pytest.raises(OSError, match="disk is full"), replace_folder(target) as folder:
        (folder / "private").mkdir()
        raise OSError("disk is full")
    assert content(target) == ["old", "old"]
    replace(target)
    assert content(target) == ["new", "new"]


@pytest.mark.tc(20)
@pytest.mark.parametrize("failing", ["export", "export.unfinished"])
def test_an_error_in_the_swap_brings_the_old_files_back(
    target: Path, monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    rename = Path.rename

    def fail_once(self: Path, new: Path) -> Path:
        if self.name == failing:
            monkeypatch.setattr(Path, "rename", rename)
            raise PermissionError("made-up error")
        return rename(self, new)

    monkeypatch.setattr(Path, "rename", fail_once)
    with pytest.raises(PermissionError):
        replace(target)
    assert content(target) == ["old", "old"]
    replace(target)
    assert content(target) == ["new", "new"]


@pytest.mark.tc(20)
@pytest.mark.parametrize("place_is_made_again", [False, True])
def test_the_next_run_repairs_a_stop_between_the_two_renames(target: Path, place_is_made_again: bool) -> None:
    target.rename(target.with_name("export.old"))
    fill(target.with_name("export.unfinished"), "never finished")
    if place_is_made_again:
        target.mkdir()
    with replace_folder(target) as folder:
        # Repaired before anything new is written, and nothing of the stopped run is left.
        assert content(target) == ["old", "old"]
        assert list(folder.iterdir()) == []
        fill(folder, "new")
    assert content(target) == ["new", "new"]


def test_a_stop_after_the_swap_leaves_only_the_new_files(target: Path) -> None:
    fill(target.with_name("export.old"), "older")
    with pytest.raises(OSError, match="stop"), replace_folder(target):
        raise OSError("stop")
    assert content(target) == ["old", "old"]
    assert not target.with_name("export.old").exists()
