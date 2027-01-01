"""tools/privacy_check.py and tools/get_jars.py."""

import hashlib
import subprocess
import sys
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

import get_jars
import privacy_check

TOOLS = Path(privacy_check.__file__).parent


def findings(content: bytes) -> list[str]:
    return [kind for _, kind in privacy_check.problems_in(content)]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"F07Q1" + b"0000123", ["text in the form of a real loan ID"]),
        (b"F07Q19900001 and A20Q49999999", []),
        (b"|" * 30, ["text in the form of a source line"]),
        (b"| a | b | c |", []),
        (b"BLS_API_KEY=" + b"0123456789abcdef" * 2, ["text in the form of a BLS key"]),
        (b"BLS_API_KEY=", []),
        (b"AKIA" + b"A" * 16, ["text in the form of a AWS key"]),
        (b"-----BEGIN OPENSSH " + b"PRIVATE KEY-----", ["text in the form of a private key"]),
    ],
)
def test_private_content_is_found(content: bytes, expected: list[str]) -> None:
    assert findings(content) == expected


def test_the_command_names_the_place_but_not_the_content(tmp_path: Path) -> None:
    secret = "F07Q1" + "0000123"
    (tmp_path / "run.log").write_text(f"one\ntwo {secret}\n", encoding="utf-8")
    command = [sys.executable, str(TOOLS / "privacy_check.py"), "--in", str(tmp_path)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "run.log:2: text in the form of a real loan ID" in result.stdout
    assert secret not in result.stdout + result.stderr


def test_every_library_has_a_checksum() -> None:
    jars = get_jars.wanted_jars(list(get_jars.GROUPS))
    assert len(jars) == len({path for _, path in jars})
    assert all(len(checksum) == 64 and path.endswith(".jar") for checksum, path in jars)
    assert any("delta-spark_4.1_2.13" in path for _, path in get_jars.wanted_jars(["delta"]))


def test_a_library_with_a_wrong_checksum_is_not_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "maven").mkdir()
    (tmp_path / "maven" / "a.jar").write_bytes(b"changed")
    (tmp_path / "jars").mkdir()
    monkeypatch.setattr(get_jars, "SERVERS", ((tmp_path / "maven").as_uri(),))
    monkeypatch.setattr(get_jars, "WAITS_SECONDS", ())
    with pytest.raises(SystemExit, match=r"a\.jar: the checksum is wrong"):
        get_jars.download("a.jar", hashlib.sha256(b"original").hexdigest(), tmp_path / "jars")
    assert list((tmp_path / "jars").iterdir()) == []
    good = hashlib.sha256(b"changed").hexdigest()
    assert get_jars.download("a.jar", good, tmp_path / "jars") == "downloaded"
    assert get_jars.download("a.jar", good, tmp_path / "jars") == "already there"


@pytest.fixture
def busy_server() -> Iterator[str]:
    """A server that answers as Maven Central did to a computer of GitHub."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_error(429)

        def log_message(self, *_: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()


def test_a_refused_download_is_tried_on_the_other_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], busy_server: str
) -> None:
    (tmp_path / "copy").mkdir()
    (tmp_path / "copy" / "a.jar").write_bytes(b"library")
    (tmp_path / "jars").mkdir()
    waits: list[int] = []
    monkeypatch.setattr(get_jars, "sleep", waits.append)
    monkeypatch.setattr(get_jars, "SERVERS", (busy_server, (tmp_path / "copy").as_uri()))
    good = hashlib.sha256(b"library").hexdigest()
    assert get_jars.download("a.jar", good, tmp_path / "jars") == "downloaded"
    assert waits == [0, 10]
    assert "a.jar: HTTP Error 429" in capsys.readouterr().out


def test_a_download_that_is_always_refused_stops_after_four_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, busy_server: str
) -> None:
    waits: list[int] = []
    monkeypatch.setattr(get_jars, "sleep", waits.append)
    monkeypatch.setattr(get_jars, "SERVERS", (busy_server,))
    with pytest.raises(SystemExit, match=r"a\.jar: HTTP Error 429.*not stored"):
        get_jars.download("a.jar", "0" * 64, tmp_path)
    assert waits == [0, 10, 30, 90]
    assert list(tmp_path.iterdir()) == []
