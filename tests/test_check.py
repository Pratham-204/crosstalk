import json
from pathlib import Path

import pytest

from crosstalk import check
from crosstalk.build import build_store
from crosstalk.check import PUBLISHED, CheckResult, run_checks

REPO = Path(__file__).resolve().parent.parent
STORE = REPO / "fixtures" / "tiny.rl"
EXPECTED = REPO / "fixtures" / "tiny" / "expected.json"
UNIONS = REPO / "fixtures" / "tiny" / "model_unions.json"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def test_check_passes_on_fixture():
    results = run_checks(STORE, EXPECTED, None, {"matrix", "coverage"})
    assert all(isinstance(result, CheckResult) for result in results)
    assert [result for result in results if not result.ok] == []
    by_group = {group: sum(1 for r in results if r.group == group) for group in ("matrix", "coverage")}
    assert by_group == {"matrix": 18, "coverage": 17}  # cells: 5 of 01, 8 of 02, 4 of 08, 1 of 09; 16 coverage rows, 1 on-list
    assert {result.source for result in results} == {"recount"}


def test_check_fails_on_wrong_expected(tmp_path, capsys):
    wrong = json.loads(EXPECTED.read_text(encoding="utf-8"))
    cell = next(c for c in wrong["cells"] if c["query"] == "01" and c["train_split"] == "wavcaps_fs" and c["eval_split"] == "esc50")
    cell["eval_items_affected"] += 1
    path = tmp_path / "wrong.json"
    path.write_text(json.dumps(wrong), encoding="utf-8")
    failures = [r for r in run_checks(STORE, path, None, {"matrix", "coverage"}) if not r.ok]
    assert [(r.group, r.key, r.relate, r.reference) for r in failures] == [("matrix", "wavcaps_fs x esc50 sound_id", 3, 4)]
    assert check.main(["--store", str(STORE), "--expected", str(path), "--only", "matrix,coverage"]) == 1
    out = capsys.readouterr().out
    assert "FAIL matrix wavcaps_fs x esc50 sound_id relate=3 recount=4" in out
    assert "PASS matrix fsd50k_train x esc50 sound_id relate=2 recount=2" in out


def test_a_relate_row_missing_from_the_reference_fails(tmp_path):
    trimmed = json.loads(EXPECTED.read_text(encoding="utf-8"))
    trimmed["cells"] = [c for c in trimmed["cells"] if not (c["query"] == "08" and c["train_split"] == "esc50")]
    path = tmp_path / "trimmed.json"
    path.write_text(json.dumps(trimmed), encoding="utf-8")
    failures = [r for r in run_checks(STORE, path, None, {"matrix"}) if not r.ok]
    assert [(r.key, r.relate, r.reference) for r in failures] == [("esc50 x fsd50k_eval sound_id", 1, 0)]


def test_a_zero_cell_in_the_reference_passes_without_a_relate_row(tmp_path):
    padded = json.loads(EXPECTED.read_text(encoding="utf-8"))
    padded["cells"].append({"query": "01", "train_split": "clotho_dev", "eval_split": "us8k", "level": "sound_id",
                            "eval_items_affected": 0, "eval_split_size": 1, "shared_sources": 0})
    path = tmp_path / "padded.json"
    path.write_text(json.dumps(padded), encoding="utf-8")
    results = run_checks(STORE, path, None, {"matrix"})
    assert all(r.ok for r in results) and len(results) == 19


def test_main_passes_and_logs_each_line(tmp_path, capsys):
    assert check.main(["--store", str(STORE), "--expected", str(EXPECTED), "--only", "matrix,coverage"]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith(("PASS", "FAIL"))]
    assert len(lines) == 35 and all(line.startswith("PASS") for line in lines)
    events = [json.loads(line) for path in (tmp_path / "build" / "logs").iterdir() for line in path.read_text(encoding="utf-8").splitlines()]
    assert sum(1 for event in events if event["event"] == "result") == 35
    assert all("seconds" in event for event in events if event["event"] == "query_done")


def test_published_freesound_is_compared_with_relate_on_the_fixture():
    results = run_checks(STORE, None, None, {"published-freesound"})
    assert len(results) == 12 and {r.source for r in results} == {"published"}
    by_key = {r.key: r for r in results}
    assert by_key["fsd50k_train x esc50 sound_id"].relate == 2 and by_key["fsd50k_train x esc50 sound_id"].reference == 399
    assert not by_key["fsd50k_train x esc50 sound_id"].ok  # the fixture is not the real data


def test_published_constants_cited():
    assert len(PUBLISHED) == 15
    for group, key, number, citation in PUBLISHED:
        assert group in ("published-freesound", "published") and key and number > 0 and citation.strip(), key
    assert {key: number for group, key, number, _ in PUBLISHED if group == "published"} == {
        "wavcaps_as x audiocaps_test video": 173,
        "pengi fsd50k_train x esc50": 399, "pengi fsd50k_train x us8k": 697}   # the model gate's anchors


def test_check_matrix_both_ways(tmp_path):
    # A non-zero YouTube cell that Relate returns and the reference lacks is a failure, not a silent extra.
    trimmed = json.loads(EXPECTED.read_text(encoding="utf-8"))
    trimmed["cells"] = [c for c in trimmed["cells"] if not (c["query"] == "02" and c["eval_split"] == "vggsound_test")]
    path = tmp_path / "trimmed.json"
    path.write_text(json.dumps(trimmed), encoding="utf-8")
    failures = [r for r in run_checks(STORE, path, None, {"matrix"}) if not r.ok]
    assert [(r.key, r.relate, r.reference) for r in failures] == [("wavcaps_as x vggsound_test video", 1, 0)]


def test_published_numbers_are_compared_with_relate_on_the_fixture():
    results = run_checks(STORE, None, None, {"published"})
    assert [(r.key, r.relate, r.reference, r.ok) for r in results] == [
        ("wavcaps_as x audiocaps_test video", 0, 173, False),
        ("pengi fsd50k_train x esc50", 0, 399, False),      # the fixture has no model called Pengi
        ("pengi fsd50k_train x us8k", 0, 697, False)]
    assert {r.source for r in results} == {"published"}


def test_published_pengi_reads_the_edge_to_fsd50k_train(tmp_path):
    # FSD50K dev maps to train and val. UrbanSound8K is reached through val only, so the train anchor stays 0.
    models = tmp_path / "models.csv"
    models.write_text(
        "model,paper_url,role,dataset,split,metric,value,quote,quote_url,status,coverage,exposure_type,caveat\n"
        "Pengi,u,trained_on,FSD50K,fsd50k_dev,,,q,u,confirmed,,audio and labels,\n"
        "Pengi,u,reports,ESC-50,esc50,accuracy,90,q,u,,,,\n"
        "Pengi,u,reports,UrbanSound8K,us8k,accuracy,70,q,u,,,,\n"
        "Pengi,u,overlap_statement,,,,,No statement on overlap in the paper,u,,,,\n", encoding="utf-8")
    store = tmp_path / "pengi.rl"
    build_store(REPO / "fixtures" / "tiny" / "rows", store, "test", models=models, split_map=REPO / "models" / "split_map.csv")
    relate = {r.key: r.relate for r in run_checks(store, None, None, {"published"})}
    assert (relate["pengi fsd50k_train x esc50"], relate["pengi fsd50k_train x us8k"]) == (2, 0)


def test_a_missing_query_file_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "QUERIES", tmp_path)
    with pytest.raises(FileNotFoundError):
        run_checks(STORE, EXPECTED, None, {"matrix"})


def models_lines(unions: Path) -> list[CheckResult]:
    return run_checks(STORE, None, unions, {"models"})


def changed_unions(tmp_path: Path, change) -> Path:
    unions = json.loads(UNIONS.read_text(encoding="utf-8"))
    change(unions)
    path = tmp_path / "unions.json"
    path.write_text(json.dumps(unions), encoding="utf-8")
    return path


def edge(unions: dict, model: str, benchmark: str, edge_id: int, train_split: str) -> dict:
    (row,) = [r for r in unions["per_edge"]
              if (r["model"], r["benchmark"], r["edge_id"], r["train_split"]) == (model, benchmark, edge_id, train_split)]
    return row


def pair(unions: dict, model: str, benchmark: str) -> dict:
    (row,) = [r for r in unions["unions"] if (r["model"], r["benchmark"]) == (model, benchmark)]
    return row


def test_check_models_pass_on_fixture():
    results = models_lines(UNIONS)
    assert [r for r in results if not r.ok] == []
    assert len(results) == 28                      # 20 per-edge lines, then low and high for each of the 4 pairs
    assert {r.group for r in results} == {"models"} and {r.source for r in results} == {"unions"}
    by_key = {r.key: (r.relate, r.reference) for r in results}
    assert by_key["M1 wavcaps_fs x esc50 edge 3"] == (3, 3)
    assert by_key["M2 audioset_balanced x audiocaps_test edge 12"] == (0, 0)
    assert (by_key["M1 x esc50 low"], by_key["M1 x esc50 high"]) == ((2, 2), (3, 3))


def test_check_models_fail_on_mismatch(tmp_path, capsys):
    def change(unions):
        edge(unions, "M1", "esc50", 3, "wavcaps_fs")["affected"] += 1
        pair(unions, "M2", "esc50")["high"] += 1
    path = changed_unions(tmp_path, change)
    failures = [r for r in models_lines(path) if not r.ok]
    assert [(r.key, r.relate, r.reference) for r in failures] == [
        ("M1 wavcaps_fs x esc50 edge 3", 3, 4), ("M2 x esc50 high", 1, 2)]
    assert check.main(["--store", str(STORE), "--unions", str(path), "--only", "models"]) == 1
    out = capsys.readouterr().out
    assert "FAIL models M1 wavcaps_fs x esc50 edge 3 relate=3 unions=4" in out
    assert "FAIL models M2 x esc50 high relate=1 unions=2" in out
    assert "PASS models M2 x esc50 low relate=1 unions=1" in out
    assert "26 passed, 2 failed" in out


def test_check_models_both_ways(tmp_path):
    # Rows Relate returns that the reference lacks fail when their count is not zero. The zero rows pass.
    def change(unions):
        unions["per_edge"] = [r for r in unions["per_edge"] if (r["model"], r["benchmark"]) != ("M2", "audiocaps_test")]
        unions["unions"] = [r for r in unions["unions"] if (r["model"], r["benchmark"]) != ("M2", "audiocaps_test")]
    results = models_lines(changed_unions(tmp_path, change))
    assert len(results) == 28
    assert {(r.key, r.relate, r.reference) for r in results if not r.ok} == {
        ("M2 audioset_unbalanced x audiocaps_test edge 12", 1, 0),
        ("M2 audioset_unbalanced x audiocaps_test edge 13", 1, 0),
        ("M2 x audiocaps_test low", 1, 0), ("M2 x audiocaps_test high", 1, 0)}


def test_check_models_a_reference_row_relate_lacks_fails(tmp_path):
    def change(unions):
        unions["per_edge"].append({**edge(unions, "M1", "esc50", 2, "fsd50k_train"), "model": "M9"})
        unions["unions"].append({**pair(unions, "M1", "esc50"), "model": "M9"})
    failures = [r for r in models_lines(changed_unions(tmp_path, change)) if not r.ok]
    assert [(r.key, r.relate, r.reference) for r in failures] == [
        ("M9 fsd50k_train x esc50 edge 2", 0, 2), ("M9 x esc50 low", 0, 2), ("M9 x esc50 high", 0, 3)]


def test_check_models_compares_the_fields_beside_the_counts(tmp_path):
    def change(unions):
        edge(unions, "M1", "esc50", 4, "clotho_dev")["coverage"] = "subset"     # a zero row: only the field differs
        edge(unions, "M2", "esc50", 13, "audioset_balanced")["status"] = "confirmed"
        edge(unions, "M2", "esc50", 10, "wavcaps_fs")["exposure_type"] = "audio only"
        pair(unions, "M1", "us8k")["cleaned"] = True
        pair(unions, "M1", "esc50")["benchmark_size"] = 6
    failures = [r for r in models_lines(changed_unions(tmp_path, change)) if not r.ok]
    assert {(r.key, r.relate, r.reference) for r in failures} == {
        ("M1 clotho_dev x esc50 edge 4 coverage", "full", "subset"),
        ("M2 audioset_balanced x esc50 edge 13 status", "partial", "confirmed"),
        ("M2 wavcaps_fs x esc50 edge 10 exposure_type", "audio and captions", "audio only"),
        ("M1 x us8k cleaned", False, True),
        ("M1 x esc50 benchmark_size", 5, 6)}
    assert "FAIL models M1 clotho_dev x esc50 edge 4 coverage relate=full unions=subset" in [
        check.format_line(r) for r in failures]


def test_the_models_group_needs_unions(capsys):
    with pytest.raises(ValueError, match="the models group needs --unions"):
        run_checks(STORE, None, None, {"models"})
    assert check.main(["--store", str(STORE), "--only", "models"]) == 2
    assert "the models group needs --unions" in capsys.readouterr().err


def test_groups_run_by_default_follow_the_references_given():
    groups = lambda results: {r.group for r in results}  # noqa: E731
    # tier2 carries its reference numbers in check.py, as the published groups do, so it runs by default too.
    assert groups(run_checks(STORE, None, UNIONS, None)) == {"published-freesound", "published", "tier2", "models"}
    assert groups(run_checks(STORE, EXPECTED, None, None)) == {"published-freesound", "published", "tier2", "matrix",
                                                               "coverage"}
    assert len(run_checks(STORE, EXPECTED, UNIONS, None)) == 12 + 3 + 4 + 35 + 28   # 4: the fixture fails both tier2 metrics twice


# The tier2 group -----------------------------------------------------------------------------------------------
FIXTURE_CLASS_MAP = REPO / "fixtures" / "tiny" / "class_map.csv"
FIXTURE_TIER2 = [("esc50", 1, 1, "worked out from fixtures/tiny/rows"), ("us8k", 0, 0, "worked out from fixtures/tiny/rows")]


def test_tier2_reference_numbers_are_the_recon_count():
    assert check.TIER2_TRAIN == ("fsd50k_train", "fsd50k_val")
    assert [entry[:3] for entry in check.TIER2] == [("esc50", 283, 189), ("us8k", 1356, 196)]
    for *_, source in check.TIER2:
        assert "recon" in source and "plain Python" in source and "publish" not in source.lower()
    assert "tier2" in check.GROUPS


def test_tier2_passes_when_the_counts_match(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(check, "TIER2", FIXTURE_TIER2)
    results = run_checks(STORE, None, None, {"tier2"}, class_map=FIXTURE_CLASS_MAP)
    assert [tuple(result) for result in results] == [
        ("tier2", "fsd50k_train+fsd50k_val x esc50", 1, 1, "recon", True),
        ("tier2", "fsd50k_train+fsd50k_val x us8k", 0, 0, "recon", True)]
    assert check.main(["--store", str(STORE), "--only", "tier2", "--class-map", str(FIXTURE_CLASS_MAP)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["PASS tier2 fsd50k_train+fsd50k_val x esc50 relate=1 recon=1",
                   "PASS tier2 fsd50k_train+fsd50k_val x us8k relate=0 recon=0", "2 passed, 0 failed"]
    events = [json.loads(line) for path in (tmp_path / "build" / "logs").iterdir() for line in path.read_text(encoding="utf-8").splitlines()]
    timed = [event for event in events if event["event"] == "query_done" and event["query"] == "04-uploader-hop.cypher"]
    assert {event["eval"] for event in timed} == {"esc50", "us8k"} and all("seconds" in event for event in timed)


@pytest.mark.parametrize("changed, failures", [
    (("esc50", 2, 1, "changed"), [("fsd50k_train+fsd50k_val x esc50", 1, 2)]),
    (("esc50", 1, 2, "changed"), [("fsd50k_train+fsd50k_val x esc50 eval_recordings", 1, 2)]),
])
def test_tier2_fails_when_a_reference_number_is_changed(monkeypatch, changed, failures):
    monkeypatch.setattr(check, "TIER2", [changed, FIXTURE_TIER2[1]])
    results = run_checks(STORE, None, None, {"tier2"}, class_map=FIXTURE_CLASS_MAP)
    assert [(r.key, r.relate, r.reference) for r in results if not r.ok] == failures
    assert check.main(["--store", str(STORE), "--only", "tier2", "--class-map", str(FIXTURE_CLASS_MAP)]) == 1


def test_tier2_fails_on_the_fixture_against_the_real_numbers():
    results = run_checks(STORE, None, None, {"tier2"})
    # The fixture is not the real data: each benchmark's clips line fails, and so does its recordings line.
    assert [(r.key, r.relate, r.reference, r.ok) for r in results] == [
        ("fsd50k_train+fsd50k_val x esc50", 1, 283, False),
        ("fsd50k_train+fsd50k_val x esc50 eval_recordings", 1, 189, False),
        ("fsd50k_train+fsd50k_val x us8k", 0, 1356, False),
        ("fsd50k_train+fsd50k_val x us8k eval_recordings", 0, 196, False)]


def test_tier2_runs_by_default_and_needs_its_class_map(tmp_path, capsys):
    groups = {result.group for result in run_checks(STORE, None, None, None)}
    assert groups == {"published-freesound", "published", "tier2"}
    with pytest.raises(ValueError, match="class map"):
        run_checks(STORE, None, None, {"tier2"}, class_map=tmp_path / "nowhere.csv")
    assert check.main(["--store", str(STORE), "--only", "tier2", "--class-map", str(tmp_path / "nowhere.csv")]) == 2
    assert "class map" in capsys.readouterr().err


# crosstalk check with no --store reads the store the other commands read, and a missing store is one line.

def _human_lines(err: str) -> list[str]:
    """stderr without the JSON log lines crosstalk.log writes beside each message."""
    return [line for line in err.splitlines() if line.strip() and not line.startswith('{"ts"')]


def test_check_without_store_reads_the_shipped_store(capsys):
    from crosstalk import cli

    # The working folder is an empty temp folder. tier2 is the cheapest group to run on the shipped store.
    assert cli.main(["check", "--only", "tier2"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[-1].endswith(" passed, 0 failed")
    assert all(line.startswith("PASS tier2 ") for line in out.splitlines()[:-1])


def test_check_on_a_missing_store_says_so_in_one_line(tmp_path, capsys):
    from crosstalk import cli

    missing = tmp_path / "nowhere.rl"
    assert cli.main(["check", "--store", str(missing), "--only", "published"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    lines = _human_lines(captured.err)
    assert len(lines) == 1, lines
    assert str(missing) in lines[0] and "does not exist" in lines[0]
    assert "Traceback" not in captured.err
    events = [json.loads(line) for path in (tmp_path / "build" / "logs").iterdir()
              for line in path.read_text(encoding="utf-8").splitlines()]
    assert [(e["stage"], e["event"]) for e in events] == [("check", "store_missing")]
    assert missing.name not in json.dumps(events)
