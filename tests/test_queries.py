import csv
import json
import re
import shutil
from pathlib import Path

import pytest

from crosstalk.build import build_store
from crosstalk.schema import SPLITS
from crosstalk.store import open_store, run_file
from oracle.model_unions import recount

REPO = Path(__file__).resolve().parent.parent
QUERIES = REPO / "queries"
STORE = REPO / "fixtures" / "tiny.rl"
EXPECTED = json.loads((REPO / "fixtures" / "tiny" / "expected.json").read_text(encoding="utf-8"))
UNIONS = json.loads((REPO / "fixtures" / "tiny" / "model_unions.json").read_text(encoding="utf-8"))
FIXTURE_ROWS = REPO / "fixtures" / "tiny" / "rows"
FIXTURE_MODELS = REPO / "fixtures" / "tiny" / "models.csv"
SPLIT_MAP = REPO / "models" / "split_map.csv"
CELL_KEYS = ("train_split", "eval_split", "level", "eval_items_affected", "eval_split_size", "shared_sources")


def run(name: str, params: dict | None = None, store: Path = STORE) -> list[list[dict]]:
    conn = open_store(store)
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


EDGE_KEYS = ("model", "benchmark", "edge_id", "train_split", "status", "coverage", "exposure_type", "affected")
UNION_KEYS = ("model", "benchmark", "low", "high", "benchmark_size", "cleaned")
EDGE_COLUMNS = {*EDGE_KEYS, "benchmark_size", "quote", "url"}
UNION_COLUMNS = {*UNION_KEYS, "overlap_statement", "overlap_url"}
STRIP_COLUMNS = {"model", "edge", "target", "quote", "url"}
REPORT_COLUMNS = {"model", "benchmark", "metric", "value", "setting", "caveat", "report_quote", "report_url"}


def model_view(model: str | None = None, store: Path = STORE) -> list[list[dict]]:
    return run("06-model-exposure.cypher", {"model": model}, store)


def fixture_claims(role: str) -> list[dict]:
    with open(FIXTURE_MODELS, encoding="utf-8", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row["role"] == role]


def test_06_matches_fixture_unions():
    per_edge, unions, _, _ = model_view()
    assert {tuple(row[key] for key in EDGE_KEYS) for row in per_edge} == {
        tuple(row[key] for key in EDGE_KEYS) for row in UNIONS["per_edge"]}
    assert len(per_edge) == 20                         # one row per edge and reported benchmark, zeros included
    assert len({(r["model"], r["benchmark"], r["edge_id"], r["train_split"]) for r in per_edge}) == 20
    assert {tuple(row[key] for key in UNION_KEYS) for row in unions} == {
        tuple(row[key] for key in UNION_KEYS) for row in UNIONS["unions"]}
    assert len(unions) == 4
    assert all(set(row) == EDGE_COLUMNS for row in per_edge) and all(set(row) == UNION_COLUMNS for row in unions)
    sizes = {row["benchmark"]: row["benchmark_size"] for row in per_edge}
    assert sizes == {"esc50": 5, "us8k": 1, "audiocaps_test": 1}


def test_06_per_edge_rows_carry_the_training_quote():
    per_edge, _, _, _ = model_view()
    quotes = {int(line): (row["quote"], row["quote_url"])
              for line, row in enumerate(csv.DictReader(open(FIXTURE_MODELS, encoding="utf-8", newline="")), start=2)
              if row["role"] == "trained_on"}
    assert quotes[12][0].startswith("Fixture quote: M2's encoder")
    for row in per_edge:
        assert (row["quote"], row["url"]) == quotes[row["edge_id"]], row


def test_06_one_row_per_benchmark():
    # M1 reports two metrics on esc50. Statements 1 and 2 take the benchmark once; statement 4 has both metrics.
    per_edge, unions, _, reports = model_view()
    assert [(row["model"], row["benchmark"]) for row in unions].count(("M1", "esc50")) == 1
    assert sum(1 for row in per_edge if (row["model"], row["benchmark"]) == ("M1", "esc50")) == 4
    m1_esc50 = sorted((row["metric"], row["value"], row["caveat"], row["report_quote"], row["setting"])
                      for row in reports
                      if (row["model"], row["benchmark"]) == ("M1", "esc50"))
    wanted = sorted((row["metric"], float(row["value"]), row["caveat"] or None, row["quote"], row["dataset"])
                    for row in fixture_claims("reports") if (row["model"], row["split"]) == ("M1", "esc50"))
    assert m1_esc50 == wanted and [metric for metric, *_ in m1_esc50] == ["accuracy", "mAP"]
    assert m1_esc50[0][2].startswith("Fixture caveat") and m1_esc50[1][2] is None
    assert [setting for *_, setting in m1_esc50] == ["ESC-50", "ESC-50 linear probe"]
    assert len(reports) == 5 and all(set(row) == REPORT_COLUMNS for row in reports)
    assert {row["report_url"] for row in reports} == {"https://example.org/fixture/m1", "https://example.org/fixture/m2"}


def test_06_strip():
    _, _, strip, _ = model_view()
    assert sorted((row["model"], row["edge"], row["target"]) for row in strip) == [
        ("M2", "APPLIED", "ub8k_esc50_vggsound"), ("M3", "APPLIED", "all_ac"), ("M3", "CLEANED_AGAINST", "esc50")]
    assert all(set(row) == STRIP_COLUMNS for row in strip)
    quotes = {(row["model"], row["role"]): (row["quote"], row["quote_url"])
              for row in fixture_claims("applied") + fixture_claims("cleaned_against")}
    for row in strip:
        assert (row["quote"], row["url"]) == quotes[(row["model"], row["edge"].lower())], row


def test_06_overlap_statement():
    _, unions, _, _ = model_view()
    stated = {row["model"]: (row["quote"], row["quote_url"]) for row in fixture_claims("overlap_statement")}
    assert stated["M1"][0] == "No statement on overlap in the paper" and stated["M2"][0].startswith("Fixture statement")
    assert len(unions) == 4
    for row in unions:
        assert (row["overlap_statement"], row["overlap_url"]) == stated[row["model"]], row


def test_06_model_parameter_narrows_every_statement():
    per_edge, unions, strip, reports = model_view("M2")
    assert len(per_edge) == 12 and len(unions) == 2 and len(reports) == 2
    assert [(row["model"], row["edge"]) for row in strip] == [("M2", "APPLIED")]
    assert {row["model"] for statement in (per_edge, unions, strip, reports) for row in statement} == {"M2"}
    assert model_view("no such model") == [[], [], [], []]
    # M3 reports nothing, so it has a strip and no exposure rows.
    per_edge, unions, strip, reports = model_view("M3")
    assert (per_edge, unions, reports) == ([], [], []) and len(strip) == 2


def test_06_rows_come_back_in_a_fixed_order():
    per_edge, unions, strip, reports = model_view()
    assert per_edge == sorted(per_edge, key=lambda r: (r["model"], r["benchmark"], r["edge_id"], r["train_split"]))
    assert unions == sorted(unions, key=lambda r: (r["model"], r["benchmark"]))
    assert strip == sorted(strip, key=lambda r: (r["model"], r["edge"], r["target"]))
    assert reports == sorted(reports, key=lambda r: (r["model"], r["benchmark"], r["metric"]))


MODELS_HEADER = "model,paper_url,role,dataset,split,metric,value,quote,quote_url,status,coverage,exposure_type,caveat\n"


def view_of_models(tmp_path: Path, *lines: str, rows: Path = FIXTURE_ROWS) -> list[list[dict]]:
    """Query 06 on `rows` with this model table. It must also agree with the recount of the same files."""
    models = tmp_path / "models.csv"
    models.write_text(MODELS_HEADER + "".join(line + "\n" for line in lines), encoding="utf-8")
    store = tmp_path / "models.rl"
    build_store(rows, store, "test", models=models, split_map=SPLIT_MAP)
    view = model_view(store=store)
    recounted = recount(rows, models, SPLIT_MAP)
    assert sorted(tuple(row[key] for key in EDGE_KEYS) for row in view[0]) == sorted(
        tuple(row[key] for key in EDGE_KEYS) for row in recounted["per_edge"])
    assert sorted(tuple(row[key] for key in UNION_KEYS) for row in view[1]) == sorted(
        tuple(row[key] for key in UNION_KEYS) for row in recounted["unions"])
    return view


def test_06_a_split_is_never_compared_with_itself(tmp_path, monkeypatch):
    # ESC-50 has two clips of recording 1001. A model that trains on ESC-50 and reports it is not exposed through it.
    monkeypatch.chdir(tmp_path)
    per_edge, unions, _, _ = view_of_models(
        tmp_path,
        "X,u,trained_on,ESC-50,esc50,,,q,u,confirmed,,audio and labels,",
        "X,u,trained_on,FSD50K,fsd50k_dev,,,q,u,confirmed,,audio and labels,",
        "X,u,reports,ESC-50,esc50,accuracy,90,q,u,,,,",
        "X,u,overlap_statement,,,,,No statement on overlap in the paper,u,,,,",
        "Y,u,trained_on,ESC-50,esc50,,,q,u,confirmed,,audio and labels,",
        "Y,u,reports,ESC-50,esc50,accuracy,90,q,u,,,,",
        "Y,u,overlap_statement,,,,,No statement on overlap in the paper,u,,,,",
    )
    assert {(row["model"], row["train_split"], row["affected"]) for row in per_edge} == {
        ("X", "esc50", 0), ("X", "fsd50k_train", 2), ("X", "fsd50k_val", 0), ("Y", "esc50", 0)}
    assert [(row["model"], row["low"], row["high"]) for row in unions] == [("X", 2, 2), ("Y", 0, 0)]


def test_06_a_model_with_no_training_edge_still_gets_its_union_row(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    per_edge, unions, _, _ = view_of_models(
        tmp_path,
        "X,u,reports,ESC-50,esc50,accuracy,90,q,u,,,,",
        "X,u,cleaned_against,ESC-50,esc50,,,q,u,confirmed,,,",
        "X,u,overlap_statement,,,,,No statement on overlap in the paper,u,,,,",
    )
    assert per_edge == []
    assert [(row["model"], row["benchmark"], row["low"], row["high"], row["benchmark_size"], row["cleaned"])
            for row in unions] == [("X", "esc50", 0, 0, 5, True)]


def test_06_low_needs_an_edge_that_is_both_confirmed_and_full(tmp_path, monkeypatch):
    # fsd50k_dev maps to train and val with coverage full, and this claim is only partial: high counts it, low does not.
    monkeypatch.chdir(tmp_path)
    _, unions, _, _ = view_of_models(
        tmp_path,
        "X,u,trained_on,FSD50K,fsd50k_dev,,,q,u,partial,,audio and labels,",
        "X,u,reports,ESC-50,esc50,accuracy,90,q,u,,,,",
        "X,u,overlap_statement,,,,,No statement on overlap in the paper,u,,,,",
    )
    assert [(row["low"], row["high"]) for row in unions] == [(0, 2)]


def test_06_a_listed_source_is_taken_out_once_and_never_below_zero(tmp_path, monkeypatch):
    # The list holds recording 1001, which has two ESC-50 clips. ESC-50 against itself stays 0, not minus 2.
    # WavCaps gets a second clip of 1001, so a count that is not distinct would take the two ESC-50 clips out twice.
    monkeypatch.chdir(tmp_path)
    rows = tmp_path / "rows"
    shutil.copytree(FIXTURE_ROWS, rows)
    with open(rows / "wavcaps_fs.csv", "a", encoding="utf-8", newline="") as handle:
        handle.write("wavcaps_fs,wavcaps_fs,1001_second,freesound,1001,,,,\n")
    per_edge, unions, _, _ = view_of_models(
        tmp_path,
        "X,u,trained_on,ESC-50,esc50,,,q,u,confirmed,,audio and labels,",
        "X,u,trained_on,FSD50K,fsd50k_dev,,,q,u,confirmed,,audio and labels,",
        "X,u,trained_on,WavCaps,wavcaps_fs,,,q,u,confirmed,,audio and captions,",
        "X,u,applied,WavCaps,ub8k_esc50_vggsound,,,q,u,confirmed,,,",
        "X,u,applied,WavCaps,all_ac,,,q,u,confirmed,,,",
        "X,u,reports,ESC-50,esc50,accuracy,90,q,u,,,,",
        "X,u,reports,ESC-50,esc50,mAP,50,q,u,,,,",
        "X,u,overlap_statement,,,,,No statement on overlap in the paper,u,,,,",
        rows=rows,
    )
    assert sorted((row["train_split"], row["affected"]) for row in per_edge) == [
        ("esc50", 0), ("fsd50k_train", 0), ("fsd50k_val", 0), ("wavcaps_fs", 1)]
    assert [(row["low"], row["high"]) for row in unions] == [(1, 1)]


# Tier 2, the uploader hop (query 04) ---------------------------------------------------------------------------
FIXTURE_CLASS_MAP = REPO / "fixtures" / "tiny" / "class_map.csv"
DEV = ["fsd50k_train", "fsd50k_val"]


def hop(eval_split: str, train: list[str] | None = None, class_map: list[dict] | None = None) -> list[dict]:
    from crosstalk.tier2 import load_class_map

    params = {"class_map": load_class_map(FIXTURE_CLASS_MAP) if class_map is None else class_map,
              "train": DEV if train is None else train, "eval": eval_split}
    (rows,) = run("04-uploader-hop.cypher", params)
    return [dict(row) for row in rows]


def test_04_matches_fixture():
    # The fixture's tier 2 case: the esc50 clip on recording 1005 has the uploader key of the fsd50k_train clip on
    # 1001, and its class, dog, maps to that clip's MID. The two esc50 clips on 1001 have the same uploader and
    # class, but they share a recording with fsd50k_train (tier 1), so tier 2 leaves them out.
    assert hop("esc50") == [{"eval_items_affected": 1, "eval_recordings": 1, "shared_uploaders": 1}]
    assert hop("us8k") == [{"eval_items_affected": 0, "eval_recordings": 0, "shared_uploaders": 0}]


def test_04_needs_a_training_clip_by_the_same_uploader():
    # fsd50k_val's one clip has another uploader. wavcaps_fs names no uploader and carries no label.
    nothing = [{"eval_items_affected": 0, "eval_recordings": 0, "shared_uploaders": 0}]
    assert hop("esc50", ["fsd50k_val"]) == nothing
    assert hop("esc50", ["wavcaps_fs"]) == nothing


def test_04_matches_a_whole_mid_of_the_class():
    nothing = [{"eval_items_affected": 0, "eval_recordings": 0, "shared_uploaders": 0}]
    bark_only = [{"dataset": "esc50", "class": "dog", "mid": "/m/05tny_"}]   # no clip by that uploader carries it
    assert hop("esc50", class_map=bark_only) == nothing
    prefix = [{"dataset": "esc50", "class": "dog", "mid": "/m/0bt9l"}]       # the start of /m/0bt9lr is no match
    assert hop("esc50", class_map=prefix) == nothing
    other_dataset = [{"dataset": "us8k", "class": "dog", "mid": "/m/0bt9lr"}]
    assert hop("esc50", class_map=other_dataset) == nothing
    assert hop("esc50", class_map=[]) == nothing


def test_tier2_no_uploader_counts_the_clips_the_hop_cannot_check():
    # esc50 has three clips with no recording in FSD50K dev (1003, 1005, 1099). ESC-50 names an uploader for 1005
    # only. The us8k clip shares its recording with fsd50k_val.
    (rows,) = run("checks/tier2-no-uploader.cypher", {"train": DEV, "eval": "esc50"})
    assert [dict(row) for row in rows] == [{"eval_items_no_tier1": 3, "eval_items_no_uploader": 2}]
    (rows,) = run("checks/tier2-no-uploader.cypher", {"train": DEV, "eval": "us8k"})
    assert [dict(row) for row in rows] == [{"eval_items_no_tier1": 0, "eval_items_no_uploader": 0}]
