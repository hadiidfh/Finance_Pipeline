"""tools/privacy_check.py and tools/get_jars.py."""

import hashlib
import subprocess
import sys
from pathlib import Path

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
    monkeypatch.setattr(get_jars, "MAVEN", (tmp_path / "maven").as_uri())
    with pytest.raises(SystemExit, match=r"a\.jar: the checksum is wrong"):
        get_jars.download("a.jar", hashlib.sha256(b"original").hexdigest(), tmp_path / "jars")
    assert list((tmp_path / "jars").iterdir()) == []
    good = hashlib.sha256(b"changed").hexdigest()
    assert get_jars.download("a.jar", good, tmp_path / "jars") == "downloaded"
    assert get_jars.download("a.jar", good, tmp_path / "jars") == "already there"
