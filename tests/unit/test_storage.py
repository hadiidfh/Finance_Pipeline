"""The storage area in local folders. The same calls against S3 are in tests/integration/test_containers.py."""

import io
from pathlib import Path

import pytest
from pyarrow import fs

from conftest import context_in
from crp.common.context import Context
from crp.common.errors import UsageError
from crp.common.settings import load_settings
from crp.common.storage import Storage, s3_keys


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Storage:
    monkeypatch.setenv("CRP_HOME", str(tmp_path))
    return Context(load_settings("dev"), "run-1", (2007,), source="files").storage


def test_write_read_and_list(storage: Storage) -> None:
    storage.write("raw/b/two.txt", io.BytesIO(b"2"))
    storage.write("raw/a/one.txt", io.BytesIO(b"1"))
    assert storage.list_files("raw") == ["raw/a/one.txt", "raw/b/two.txt"]
    assert storage.open("raw/a/one.txt").read() == b"1"
    assert storage.exists("raw/a/one.txt")
    assert not storage.exists("raw/a/two.txt")
    assert storage.list_files("nothing") == []


def test_an_interrupted_write_leaves_no_file_with_the_final_name(storage: Storage) -> None:
    class Broken(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            raise OSError("disk error")

    with pytest.raises(OSError, match="disk error"):
        storage.write("raw/a/one.txt", Broken(b"1"))
    assert not storage.exists("raw/a/one.txt")


def test_a_local_file_is_used_in_place(storage: Storage, tmp_path: Path) -> None:
    storage.write("raw/a/one.txt", io.BytesIO(b"1"))
    with storage.local_copy("raw/a/one.txt", tmp_path / "work") as path:
        assert path == Path(storage.root) / "raw/a/one.txt"


def test_the_bucket_is_made_before_the_first_table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spark makes folders but no bucket. On a new storage, nothing else may have made it before."""
    stand_in = fs.SubTreeFileSystem(str(tmp_path / "s3"), fs.LocalFileSystem())
    monkeypatch.setattr("crp.common.storage._s3", lambda settings: stand_in)
    monkeypatch.setattr("crp.common.context.build_session", lambda settings, use_s3: None)
    (tmp_path / "s3").mkdir()
    assert context_in(tmp_path / "home", source="kafka").tables
    assert [path.name for path in (tmp_path / "s3").iterdir()] == ["crp-dev"]


def test_the_storage_keys_must_be_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRP_S3_ACCESS_KEY", "a")
    monkeypatch.delenv("CRP_S3_SECRET_KEY", raising=False)
    with pytest.raises(UsageError, match="CRP_S3_ACCESS_KEY and CRP_S3_SECRET_KEY must be set"):
        s3_keys()
