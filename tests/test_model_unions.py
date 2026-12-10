import json
from pathlib import Path

import pytest

from oracle import model_unions
from oracle.model_unions import RecountError, recount

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE = REPO_ROOT / "fixtures" / "tiny"
SPLIT_MAP = REPO_ROOT / "models" / "split_map.csv"
COMMITTED = REPO_ROOT / "oracle" / "model_unions.json"
RAW_ROWS = REPO_ROOT / "build" / "rows"
HEADER = "model,paper_url,role,dataset,split,metric,value,quote,quote_url,status,coverage,exposure_type,caveat\n"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


@pytest.fixture(scope="module")
def fixture_result() -> dict:
    return recount(FIXTURE / "rows", FIXTURE / "models.csv", SPLIT_MAP)


def edges(result: dict, model: str, benchmark: str) -> dict[tuple[int, str], int]:
    return {(r["edge_id"], r["train_split"]): r["affected"] for r in result["per_edge"]
            if (r["model"], r["benchmark"]) == (model, benchmark)}


def union(result: dict, model: str, benchmark: str) -> tuple:
    (row,) = [r for r in result["unions"] if (r["model"], r["benchmark"]) == (model, benchmark)]
    return row["low"], row["high"], row["benchmark_size"], row["cleaned"]


# The fixture, counted by hand from fixtures/tiny/rows and fixtures/tiny/models.csv

def test_m1_per_edge(fixture_result):
    """fsd50k_dev maps to train and val (line 2); WavCaps is a subset (3); Clotho dev is unclear and has no source (4)."""
    assert edges(fixture_result, "M1", "esc50") == {
        (2, "fsd50k_train"): 2, (2, "fsd50k_val"): 0, (3, "wavcaps_fs"): 3, (4, "clotho_dev"): 0}
    assert edges(fixture_result, "M1", "us8k") == {
        (2, "fsd50k_train"): 0, (2, "fsd50k_val"): 1, (3, "wavcaps_fs"): 0, (4, "clotho_dev"): 0}


def test_m1_low_counts_only_confirmed_full_splits(fixture_result):
    assert union(fixture_result, "M1", "esc50") == (2, 3, 5, False)   # WavCaps (subset) adds recording 1003 to high
    assert union(fixture_result, "M1", "us8k") == (1, 1, 1, False)


def test_m2_applied_list_removes_its_sources(fixture_result):
    """M2 applied ub8k_esc50_vggsound, which lists recording 1001, so only 1003 counts through WavCaps."""
    assert edges(fixture_result, "M2", "esc50")[(10, "wavcaps_fs")] == 1
    assert union(fixture_result, "M2", "esc50") == (1, 1, 5, False)


def test_m2_youtube_through_both_audioset_rows(fixture_result):
    """audioset_2m_train (line 12, full) and audioset_unstated (line 13, subset) both reach video fixtureVidC."""
    found = edges(fixture_result, "M2", "audiocaps_test")
    assert found[(12, "audioset_unbalanced")] == 1 and found[(13, "audioset_unbalanced")] == 1
    assert found[(12, "audioset_balanced")] == 0 and found[(11, "clotho_eval")] == 0
    coverage = {(r["edge_id"], r["train_split"]): r["coverage"] for r in fixture_result["per_edge"] if r["model"] == "M2"}
    assert coverage[(12, "audioset_unbalanced")] == "full" and coverage[(13, "audioset_unbalanced")] == "subset"
    assert union(fixture_result, "M2", "audiocaps_test") == (1, 1, 1, False)


def test_fixture_shape(fixture_result):
    assert len(fixture_result["per_edge"]) == 4 * 2 + 6 * 2   # edges x reported benchmarks, zeros included
    assert len(fixture_result["unions"]) == 4
    assert fixture_result["dropped"] == [{"model": "M1", "table_split": "freesound_unstated", "reason": "private crawl"}]
    assert not any(r["model"] == "M3" for r in fixture_result["unions"])   # M3 reports nothing
    assert set(fixture_result["per_edge"][0]) == {"model", "benchmark", "edge_id", "train_split", "status", "coverage",
                                                   "exposure_type", "affected"}


# Split-map rules, on small hand-written tables

def _models(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "models.csv"
    path.write_text(HEADER + "".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def test_fallback_other_and_cleaned(tmp_path):
    models = _models(
        tmp_path,
        "X,u,trained_on,AS,audioset_strong_train,,,q,u,confirmed,,audio and labels,",
        "X,u,trained_on,BBC,other,,,q,u,confirmed,,audio only,",
        "X,u,reports,AudioCaps,audiocaps_test,SPIDEr,0.4,q,u,confirmed,,,",
        "X,u,cleaned_against,AudioCaps,audiocaps_test,,,q,u,confirmed,,,",
    )
    result = recount(FIXTURE / "rows", models, SPLIT_MAP)
    assert {(r["train_split"], r["coverage"]) for r in result["per_edge"]} == {
        ("audioset_balanced", "subset"), ("audioset_unbalanced", "subset")}   # no strong-label split: the fallback
    assert union(result, "X", "audiocaps_test") == (0, 1, 1, True)           # subset never counts in low
    assert result["dropped"] == [{"model": "X", "table_split": "other", "reason": "not in the graph"}]


def test_unknown_split_names_the_line(tmp_path):
    models = _models(tmp_path, "X,u,trained_on,Y,no_such_split,,,q,u,confirmed,,audio only,")
    with pytest.raises(RecountError, match="line 2"):
        recount(FIXTURE / "rows", models, SPLIT_MAP)


def test_cli_writes_the_file(tmp_path):
    out = tmp_path / "out" / "model_unions.json"
    assert model_unions.main(["--rows", str(FIXTURE / "rows"), "--models", str(FIXTURE / "models.csv"),
                              "--out", str(out)]) == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["generated_by"] == "oracle/model_unions.py"
    assert written["unions"] == recount(FIXTURE / "rows", FIXTURE / "models.csv", SPLIT_MAP)["unions"]
    assert model_unions.main(["--rows", str(tmp_path / "none")]) == 1


# The committed answer file, from the real rows and models/models.csv

@pytest.fixture(scope="module")
def committed() -> dict:
    return json.loads(COMMITTED.read_text(encoding="utf-8"))


def test_committed_file_covers_every_reported_pair(committed):
    assert committed["generated_by"] == "oracle/model_unions.py" and committed["rows_dir"] == "build/rows"
    assert len(committed["unions"]) == 29   # 67 reports rows over 29 model and benchmark pairs (schema.md)
    assert all(r["low"] <= r["high"] <= r["benchmark_size"] for r in committed["unions"])


def test_committed_file_has_the_model_gate_numbers(committed):
    """Pengi's FSD50K-train edge gives LAION-CLAP's published train cells: 399 ESC-50 clips, 697 UrbanSound8K slices."""
    pengi = {(r["benchmark"], r["train_split"]): r["affected"] for r in committed["per_edge"]
             if r["model"] == "Pengi" and r["edge_id"] == 3}
    assert pengi[("esc50", "fsd50k_train")] == 399 and pengi[("us8k", "fsd50k_train")] == 697


def test_committed_file_drops_what_the_map_drops(committed):
    assert {(d["model"], d["table_split"]) for d in committed["dropped"]} >= {
        ("Pengi", "freesound_unstated"), ("AudioLDM-L-Full", "freesound_unstated"), ("LTU", "wavcaps_soundbible")}


@pytest.mark.live
def test_committed_file_is_current(committed):
    """The gate's diff: a fresh recount from build/rows equals the committed file."""
    if not RAW_ROWS.is_dir():
        pytest.skip("build/rows is not built")
    assert recount(RAW_ROWS, REPO_ROOT / "models" / "models.csv", SPLIT_MAP) == {**committed, "rows_dir": RAW_ROWS.as_posix()}
