import os
import re
import stat
from pathlib import Path

import pytest

from crosstalk import store
from crosstalk.store import REPO_ROOT, RelateNotInstalled, open_store, relate_bin, relate_env, relate_version, run_file


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def test_relate_bin_ignores_path(tmp_path, monkeypatch):
    fake_dir = tmp_path / "on_path"
    fake_dir.mkdir()
    for name in ("relate", "relate.exe"):
        fake = fake_dir / name
        fake.write_text("#!/bin/sh\necho fake\n")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(fake_dir) + os.pathsep + os.environ["PATH"])
    empty_root = tmp_path / "no_relate_here"
    empty_root.mkdir()
    with pytest.raises(RelateNotInstalled, match="scripts/install-relate.sh"):
        relate_bin(empty_root)


def test_relate_bin_is_the_repo_local_binary():
    path = relate_bin()
    assert path.is_file()
    assert path.parent == REPO_ROOT / ".relate" / "bin"


def test_relate_env_turns_telemetry_off(monkeypatch):
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)
    env = relate_env()
    assert env["DO_NOT_TRACK"] == "1" and env["RELATE_TELEMETRY"] == "0"
    assert env["PATH"] == os.environ["PATH"]


def test_relate_version_is_the_pinned_release():
    assert relate_version() == "1.5.0"


def test_run_file_splits_statements(tmp_path):
    query = tmp_path / "two.cypher"
    query.write_text(
        "// counts splits\nMATCH (s:Split) RETURN count(s) AS splits;\n\n"
        "MATCH (s:Split)\nWHERE s.name = $name\nRETURN s.role AS role;\n",
        encoding="utf-8",
    )
    conn = open_store(REPO_ROOT / "fixtures" / "tiny.rl")
    try:
        results = run_file(conn, query, {"name": "esc50"})
    finally:
        conn.close()
    assert results == [[{"splits": 18}], [{"role": "benchmark"}]]


def test_open_store_is_read_only_by_default(tmp_path):
    conn = open_store(REPO_ROOT / "fixtures" / "tiny.rl")
    try:
        with pytest.raises(Exception):
            conn.execute("CREATE (:Scratch {made_by: 'a test'})").fetchall()
    finally:
        conn.close()
    assert store.open_store.__defaults__ == (True,)


def test_install_hint_fits_the_system():
    """A Windows shell may have no bash, so the hint leads with the PowerShell installer there."""
    windows, other = store.install_command(windows=True), store.install_command(windows=False)
    assert windows.startswith("powershell -ExecutionPolicy Bypass -File scripts\\install-relate.ps1")
    assert "bash scripts/install-relate.sh" in windows   # Git Bash on Windows still works
    assert other == "bash scripts/install-relate.sh"
    for hint in (windows, other):
        for script in re.findall(r"scripts[\\/][\w.-]+", hint):
            assert (store.REPO_ROOT / script.replace("\\", "/")).is_file(), script


def test_missing_binary_message_carries_this_systems_hint(tmp_path):
    with pytest.raises(RelateNotInstalled) as error:
        relate_bin(tmp_path)
    assert str(error.value).endswith(f"Run: {store.install_command()}")
