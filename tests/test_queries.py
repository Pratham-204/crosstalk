import json
import re
from pathlib import Path

import pytest

from crosstalk.schema import SPLITS
from crosstalk.store import open_store, run_file

REPO = Path(__file__).resolve().parent.parent
QUERIES = REPO / "queries"
STORE = REPO / "fixtures" / "tiny.rl"
EXPECTED = json.loads((REPO / "fixtures" / "tiny" / "expected.json").read_text(encoding="utf-8"))
CELL_KEYS = ("train_split", "eval_split", "level", "eval_items_affected", "eval_split_size", "shared_sources")


def run(name: str, params: dict | None = None) -> list[list[dict]]:
    conn = open_store(STORE)
    try:
        return run_file(conn, QUERIES / name, params)
    finally:
        conn.close()


def cells(rows: list[dict]) -> set[tuple]:
    return {tuple(row[key] for key in CELL_KEYS) for row in rows}


def expected_cells(query: str) -> set[tuple]:
    return {tuple(cell[key] for key in CELL_KEYS) for cell in EXPECTED["cells"] if cell["query"] == query}


def test_01_matches_fixture():
    (rows,) = run("01-matrix-freesound.cypher")
    assert cells(rows) == expected_cells("01")
    assert len(rows) == 5


def test_01_has_no_benchmark_pairs():
    (rows,) = run("01-matrix-freesound.cypher")
    assert rows
    for row in rows:
        assert SPLITS[row["train_split"]].role != "benchmark", row
        assert SPLITS[row["train_split"]].matrix_row and SPLITS[row["eval_split"]].matrix_col, row


def test_08_matches_fixture():
    rows = [row for statement in run("08-benchmark-overlap.cypher") for row in statement]
    assert cells(rows) == expected_cells("08")
    assert {row["family"] for row in rows} == {"freesound", "youtube"}
    for row in rows:
        assert SPLITS[row["train_split"]].role == SPLITS[row["eval_split"]].role == "benchmark", row


def test_05_matches_fixture():
    coverage, on_list = run("05-exclusion-coverage.cypher")
    got = {(r["list_name"], r["train_split"], r["eval_split"], r["eval_items_affected"], r["covered"]) for r in coverage}
    want = {(r["list_name"], r["train_split"], r["eval_split"], r["eval_items_affected"], r["covered"]) for r in EXPECTED["coverage"]}
    assert got == want
    assert {r["owner"] for r in coverage} == {"WavCaps"}
    assert [(r["list_name"], r["eval_split"], r["eval_items"], r["sources"]) for r in on_list] == [
        (r["list_name"], r["eval_split"], r["eval_items"], r["sources"]) for r in EXPECTED["on_list"]
    ]


def test_wavcaps_list_agreement_on_fixture():
    (rows,) = run("checks/wavcaps-list-agreement.cypher")
    assert rows == [{"listed": 1, "derived": 2, "both": 1}]


def test_split_sizes():
    (rows,) = run("checks/split-sizes.cypher")
    assert len(rows) == 18
    sizes = {row["split"]: row["size"] for row in rows}
    assert sizes == EXPECTED["split_sizes"]
    assert sizes["esc50"] == 5


def test_no_exists_in_queries():
    files = sorted(QUERIES.rglob("*.cypher"))
    assert len(files) >= 5
    for path in files:
        code = "\n".join(line.split("//")[0] for line in path.read_text(encoding="utf-8").splitlines())
        assert not re.search(r"exists", code, re.IGNORECASE), path
        assert not re.search(r"\b(COUNT|COLLECT)\s*\{", code, re.IGNORECASE), path
        assert not re.search(r"\bCALL\s*(\([^)]*\))?\s*\{", code, re.IGNORECASE), path


@pytest.mark.parametrize("text", ["WHERE exists((a)-->(b))", "RETURN COUNT{ (a)-->(b) }", "RETURN collect { MATCH (a) RETURN a }",
                                  "CALL (p) { MATCH (p)-->(q) RETURN q }", "CALL { MATCH (a) RETURN a }"])
def test_the_subquery_patterns_catch_each_banned_form(text):
    hit = (re.search(r"exists", text, re.IGNORECASE) or re.search(r"\b(COUNT|COLLECT)\s*\{", text, re.IGNORECASE)
           or re.search(r"\bCALL\s*(\([^)]*\))?\s*\{", text, re.IGNORECASE))
    assert hit, text


def youtube_matrix() -> list[dict]:
    return [row for statement in run("02-matrix-youtube.cypher") for row in statement]


def test_02_matches_fixture():
    rows = youtube_matrix()
    assert cells(rows) == expected_cells("02")
    assert len(rows) == 8
    assert {row["level"] for row in rows} == {"video", "start", "window"}
    for row in rows:
        assert SPLITS[row["train_split"]].family == SPLITS[row["eval_split"]].family == "youtube", row
        assert SPLITS[row["train_split"]].matrix_row and SPLITS[row["eval_split"]].matrix_col, row


def test_window_skips_null_start():
    # Video B's AudioSet-SL clip has no known start, so it counts at video level and at no finer level.
    levels = {row["level"] for row in youtube_matrix()
              if (row["train_split"], row["eval_split"]) == ("wavcaps_as", "vggsound_test")}
    assert levels == {"video"}


def test_window_needs_starts_under_ten_seconds_apart():
    # Video E: starts 0 and 40.
    levels = {row["level"] for row in youtube_matrix()
              if (row["train_split"], row["eval_split"]) == ("vggsound_train", "audioset_eval")}
    assert levels == {"video"}


def proof(uid: str) -> list[dict]:
    (rows,) = run("03-proof-path.cypher", {"uid": uid})
    return rows


PROOF_KEYS = {"eval_uid", "eval_split", "source_kind", "source_id", "train_uid", "train_split", "train_role",
              "model", "model_status"}


def test_03_path_and_no_path():
    rows = proof("esc50:1-1001-A-0.wav")
    assert all(set(row) == PROOF_KEYS for row in rows)
    assert {(r["eval_uid"], r["eval_split"], r["source_kind"], r["source_id"]) for r in rows} == {
        ("esc50:1-1001-A-0.wav", "esc50", "recording", "1001")}
    assert {(r["train_uid"], r["train_split"], r["train_role"]) for r in rows} == {
        ("fsd50k_train:1001", "fsd50k_train", "training"), ("wavcaps_fs:1001", "wavcaps_fs", "training")}

    unaffected = proof("esc50:5-1099-A-9.wav")
    assert len(unaffected) == 1
    assert (unaffected[0]["source_kind"], unaffected[0]["source_id"]) == ("recording", "1099")
    assert [unaffected[0][key] for key in ("train_uid", "train_split", "train_role", "model", "model_status")] == [None] * 5

    assert proof("esc50:no-such-clip.wav") == []


def test_03_follows_videos_and_names_the_other_split_role():
    rows = proof("audioset_eval:fixtureVidA_30")
    assert {(r["source_kind"], r["source_id"], r["train_uid"], r["train_role"]) for r in rows} == {
        ("video", "fixtureVidA", "wavcaps_as:YfixtureVidA.wav", "training")}
    # A clip of another benchmark on the same recording is a path too, and its role says what it is.
    roles = {(r["train_split"], r["train_role"]) for r in proof("esc50:3-1003-A-5.wav")}
    assert roles == {("fsd50k_eval", "benchmark"), ("wavcaps_fs", "training")}


def test_03_never_pairs_a_clip_with_its_own_split():
    # 1001 has two ESC-50 clips; fold overlap is query 09's subject, not a proof path.
    assert "esc50" not in {r["train_split"] for r in proof("esc50:1-1001-A-0.wav")}


def test_03_clip_with_no_source_returns_one_row():
    (row,) = proof("clotho_dev:dev_no_source.wav")
    assert (row["eval_split"], row["source_kind"], row["source_id"], row["train_uid"]) == ("clotho_dev", None, None, None)


def audit(train: list[str], eval_split: str, clip_ids: list[str] | None = None) -> list[dict]:
    (rows,) = run("07-audit-manifest.cypher", {"train": train, "eval": eval_split, "clip_ids": clip_ids})
    return rows


def manifest(rows: list[dict]) -> set[tuple]:
    return {(r["eval_uid"], r["source_kind"], r["source_id"], r["train_split"]) for r in rows}


def test_07_union_of_splits():
    rows = audit(["fsd50k_train", "wavcaps_fs"], "esc50")
    assert manifest(rows) == {
        ("esc50:1-1001-A-0.wav", "recording", "1001", "fsd50k_train"),
        ("esc50:2-1001-B-0.wav", "recording", "1001", "fsd50k_train"),
        ("esc50:1-1001-A-0.wav", "recording", "1001", "wavcaps_fs"),
        ("esc50:2-1001-B-0.wav", "recording", "1001", "wavcaps_fs"),
        ("esc50:3-1003-A-5.wav", "recording", "1003", "wavcaps_fs"),
    }
    assert len(rows) == 5                                 # one row per clip, source and training split
    assert len({row["eval_uid"] for row in rows}) == 3   # the CLI's count: each affected clip once


def test_07_clip_ids_narrow_the_audit():
    rows = audit(["fsd50k_train", "wavcaps_fs"], "esc50", ["esc50:3-1003-A-5.wav", "esc50:5-1099-A-9.wav"])
    assert manifest(rows) == {("esc50:3-1003-A-5.wav", "recording", "1003", "wavcaps_fs")}


def test_07_youtube_and_nothing_affected():
    assert manifest(audit(["wavcaps_as", "vggsound_train"], "audioset_eval")) == {
        ("audioset_eval:fixtureVidA_30", "video", "fixtureVidA", "wavcaps_as"),
        ("audioset_eval:fixtureVidE_40", "video", "fixtureVidE", "vggsound_train"),
    }
    assert audit(["clotho_dev"], "esc50") == []
    assert audit(["esc50"], "esc50") == []               # a split is never audited against itself


def test_09_matches_fixture():
    (rows,) = run("09-fold-overlap.cypher")
    assert cells(rows) == expected_cells("09")
    assert len(rows) == 1
