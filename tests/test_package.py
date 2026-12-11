import hashlib
import json
import os
from pathlib import Path

import pytest

from crosstalk import package as packaging
from crosstalk.check import GROUPS, CheckResult
from crosstalk.package import PackageError, package

HELD = PermissionError(13, "The process cannot access the file because it is being used by another process")


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def passing() -> list[CheckResult]:
    """One passing line in every group, the least a full check prints."""
    return [CheckResult(group, f"{group} line", 1, 1, "recount", True) for group in GROUPS]


def stores(tmp_path: Path) -> tuple[Path, Path]:
    """A built store and the shipped store it would replace, with different bytes."""
    built = tmp_path / "build" / "crosstalk.rl"
    shipped = tmp_path / "data" / "crosstalk.rl"
    for path, content in ((built, b"new store"), (shipped, b"old store")):
        path.parent.mkdir()
        path.write_bytes(content)
    return built, shipped


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def beside(shipped: Path) -> list[str]:
    return sorted(path.name for path in shipped.parent.iterdir())


def logged(tmp_path: Path, event: str) -> list[dict]:
    lines = [json.loads(line) for path in (tmp_path / "build" / "logs").iterdir()
             for line in path.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line["stage"] == "package" and line["event"] == event]


def test_failed_check_keeps_store(tmp_path):
    built, shipped = stores(tmp_path)
    failed = CheckResult("matrix", "fsd50k_train x esc50 sound_id", 2, 3, "recount", False)

    assert package(built, shipped, [*passing(), failed], "run") is False

    assert sha256(shipped.read_bytes()) == sha256(b"old store")
    assert beside(shipped) == ["crosstalk.rl"]
    assert [(line["failed"], line["missing"]) for line in logged(tmp_path, "kept")] == [(1, [])]


def test_atomic_replace(tmp_path, monkeypatch):
    built, shipped = stores(tmp_path)
    swaps = []
    replace = os.replace

    def watched(staged, target):
        swaps.append((Path(staged).name, Path(target), Path(staged).read_bytes(), Path(target).read_bytes()))
        replace(staged, target)

    monkeypatch.setattr(packaging.os, "replace", watched)
    assert package(built, shipped, passing(), "run") is True

    # One swap. Before it, the whole copy sits beside the shipped store, which still holds the old bytes.
    assert swaps == [("crosstalk.rl.new", shipped, b"new store", b"old store")]
    assert shipped.read_bytes() == b"new store"
    assert built.read_bytes() == b"new store"
    assert beside(shipped) == ["crosstalk.rl"]
    assert [(line["old_sha256"], line["new_sha256"]) for line in logged(tmp_path, "replaced")] == [
        (sha256(b"old store"), sha256(b"new store"))]


def test_held_store_message(tmp_path, monkeypatch):
    built, shipped = stores(tmp_path)

    def refuse(staged, target):
        raise HELD

    monkeypatch.setattr(packaging.os, "replace", refuse)
    with pytest.raises(PackageError, match="stop crosstalk serve first"):
        package(built, shipped, passing(), "run")

    assert shipped.read_bytes() == b"old store"
    assert beside(shipped) == ["crosstalk.rl"]
    assert len(logged(tmp_path, "held")) == 1


def test_the_first_package_needs_no_shipped_store(tmp_path):
    built = tmp_path / "crosstalk.rl"
    built.write_bytes(b"new store")
    shipped = tmp_path / "data" / "crosstalk.rl"

    assert package(built, shipped, passing(), "run") is True

    assert shipped.read_bytes() == b"new store"
    assert [line["old_sha256"] for line in logged(tmp_path, "replaced")] == [None]


@pytest.mark.parametrize("skipped", [["models"], ["published", "published-freesound"], list(GROUPS)])
def test_a_check_that_skipped_a_group_keeps_store(tmp_path, skipped):
    built, shipped = stores(tmp_path)
    results = [result for result in passing() if result.group not in skipped]

    assert package(built, shipped, results, "run") is False

    assert shipped.read_bytes() == b"old store"
    assert [(line["failed"], line["missing"]) for line in logged(tmp_path, "kept")] == [(0, sorted(skipped))]
