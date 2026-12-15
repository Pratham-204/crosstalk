import json

import pytest

from audit_browser import run_audit
from crosstalk.store import REPO_ROOT, open_store


def _recordings(split):
    db = open_store(REPO_ROOT / "fixtures" / "tiny.rl")
    try:
        rows = db.execute(
            "MATCH (c:Clip {split: $split})-[:CUT_FROM]->(r:Recording) "
            "RETURN r.fsid AS id ORDER BY c.fold, r.fsid", {"split": split}
        ).fetchall()
        return [str(row["id"]) for row in rows]
    finally:
        db.close()


@pytest.mark.parametrize(("width", "fragment"), [(390, True), (1280, False)])
def test_example_at_the_pages_route(tmp_path, width, fragment):
    seen = run_audit(tmp_path, width, fragment)
    assert "error" not in seen, seen
    assert seen["dimensions"] == [width, width]
    assert seen["initial"] == seen["restored"] == seen["rerun"] == [3, 2, 2]
    assert seen["changed"] == [2, 1, 3]
    expected = [
        [1, "1001", "match", ["ref_1", "ref_2"], None],
        [2, "1001", "match", ["ref_1", "ref_2"], "1"],
        [3, "1003", "match", ["ref_2"], None],
        [4, "1005", "no_match", [], None],
        [5, "1099", "no_match", [], None],
    ]
    assert seen["initialRows"] == expected
    assert [row[1] for row in seen["initialRows"]] == _recordings("esc50")
    assert seen["references"] == [_recordings("fsd50k_train"), _recordings("wavcaps_fs")]
    expected[2] = [3, "1003", "no_match", [], None]
    assert seen["changedRows"] == expected
    assert "row 1" in seen["duplicate"]
    assert seen["reset"] == [True, True, "example-button"]


@pytest.mark.parametrize("missing", ["worker.mjs", "vendor/csv-parse/sync.mjs"])
def test_missing_dependency_never_looks_like_zero_matches(tmp_path, missing):
    seen = run_audit(tmp_path, 390, fragment=True, missing=missing)
    assert "error" not in seen, seen
    assert seen["hidden"] and seen["count"] == 0
    assert seen["retry"] == "Try again"
    assert "could not load" in seen["message"]
    assert seen["diagnostics"]
    events = json.loads(seen["diagnostics"])
    assert events[0]["state"] == "loading"
    assert events[-1] == {"runId": events[0]["runId"], "state": "failed", "code": "worker_load"}
    assert all(set(event) <= {"runId", "state", "code", "count"} for event in events)
