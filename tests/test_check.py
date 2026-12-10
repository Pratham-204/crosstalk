import json
from pathlib import Path

import pytest

from crosstalk import check
from crosstalk.check import PUBLISHED, CheckResult, run_checks

REPO = Path(__file__).resolve().parent.parent
STORE = REPO / "fixtures" / "tiny.rl"
EXPECTED = REPO / "fixtures" / "tiny" / "expected.json"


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
    assert len(PUBLISHED) == 13
    for group, key, number, citation in PUBLISHED:
        assert group in ("published-freesound", "published") and key and number > 0 and citation.strip(), key
    assert {key: number for group, key, number, _ in PUBLISHED if group == "published"} == {"wavcaps_as x audiocaps_test video": 173}


def test_check_matrix_both_ways(tmp_path):
    # A non-zero YouTube cell that Relate returns and the reference lacks is a failure, not a silent extra.
    trimmed = json.loads(EXPECTED.read_text(encoding="utf-8"))
    trimmed["cells"] = [c for c in trimmed["cells"] if not (c["query"] == "02" and c["eval_split"] == "vggsound_test")]
    path = tmp_path / "trimmed.json"
    path.write_text(json.dumps(trimmed), encoding="utf-8")
    failures = [r for r in run_checks(STORE, path, None, {"matrix"}) if not r.ok]
    assert [(r.key, r.relate, r.reference) for r in failures] == [("wavcaps_as x vggsound_test video", 1, 0)]


def test_published_173_is_compared_with_relate_on_the_fixture():
    (result,) = run_checks(STORE, None, None, {"published"})
    assert (result.key, result.relate, result.reference, result.ok) == ("wavcaps_as x audiocaps_test video", 0, 173, False)


def test_a_missing_query_file_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "QUERIES", tmp_path)
    with pytest.raises(FileNotFoundError):
        run_checks(STORE, EXPECTED, None, {"matrix"})
