import re
import shutil
import subprocess
from pathlib import Path

import pytest

from crosstalk import export_page
from crosstalk.export_page import collect, read_data_js
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT

FIXTURE = REPO_ROOT / "fixtures" / "tiny.rl"
SITE = REPO_ROOT / "site"
FORBIDDEN = ("same clip", "cheat", "inflat", "leak")


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


@pytest.fixture(scope="module")
def data() -> dict:
    return collect(FIXTURE)


def cell(cells: list[dict], train: str, eval_split: str, level: str) -> tuple:
    (found,) = [c for c in cells if (c["train_split"], c["eval_split"], c["level"]) == (train, eval_split, level)]
    return found["eval_items_affected"], found["eval_split_size"], found["shared_sources"]


def test_matrix_cells_are_the_query_rows(data):
    freesound, youtube = data["matrix"]["freesound"], data["matrix"]["youtube"]
    assert cell(freesound, "fsd50k_train", "esc50", "sound_id") == (2, 5, 1)
    assert cell(freesound, "wavcaps_fs", "esc50", "sound_id") == (3, 5, 2)
    assert {c["level"] for c in youtube} == {"video", "start", "window"}
    assert cell(youtube, "wavcaps_as", "audioset_eval", "video") == (1, 3, 1)
    assert all(c["level"] == "sound_id" for c in freesound)


def test_benchmark_pairs_folds_and_coverage(data):
    pairs = {(p["train_split"], p["eval_split"], p["family"]) for p in data["benchmark_pairs"]}
    assert ("audioset_eval", "vggsound_test", "youtube") in pairs and ("esc50", "fsd50k_eval", "freesound") in pairs
    assert cell(data["folds"], "esc50 (other folds)", "esc50", "sound_id") == (2, 5, 1)
    esc50_lists = {r["list_name"]: (r["eval_items_affected"], r["covered"]) for r in data["coverage"]["wavcaps"]
                   if (r["train_split"], r["eval_split"]) == ("wavcaps_fs", "esc50")}
    assert esc50_lists["ub8k_esc50_vggsound"] == (3, 2) and esc50_lists["wavcaps_any"] == (3, 2)
    assert data["coverage"]["dcase"] == [{"list_name": "dcase2024", "eval_split": "clotho_eval", "eval_items": 1,
                                          "sources": 1}]


def test_splits_carry_the_contract_flags_and_sizes(data):
    assert set(data["splits"]) == set(SPLITS)
    for name, info in SPLITS.items():
        exported = data["splits"][name]
        assert (exported["family"], exported["role"], exported["matrix_row"], exported["matrix_col"]) == \
            (info.family, info.role, info.matrix_row, info.matrix_col)
    assert data["splits"]["esc50"]["size"] == 5


def test_default_worked_paths_one_per_family(data):
    assert [path["uid"] for path in data["worked"]] == ["esc50:1-1001-A-0.wav", "audioset_eval:fixtureVidA_30"]
    first = data["worked"][0]["paths"]
    assert {(r["source_kind"], r["source_id"]) for r in first} == {("recording", "1001")}
    assert {r["train_split"] for r in first} == {"fsd50k_train", "wavcaps_fs"}


def test_worked_override_and_unknown_uid():
    data = collect(FIXTURE, ["esc50:5-1099-A-9.wav"])
    assert [path["uid"] for path in data["worked"]] == ["esc50:5-1099-A-9.wav"]
    assert data["worked"][0]["paths"][0]["train_uid"] is None
    with pytest.raises(export_page.ExportError, match="no such clip"):
        collect(FIXTURE, ["esc50:not-there.wav"])


def test_store_named_without_a_local_path(data, tmp_path):
    assert data["store"]["file"] == "tiny.rl" and data["store"]["fixture"] is True
    assert re.fullmatch(r"[0-9a-f]{64}", data["store"]["sha256"])
    copy = tmp_path / "copy.rl"
    shutil.copy(FIXTURE, copy)
    assert collect(copy)["store"]["fixture"] is False
    out = tmp_path / "data.js"
    export_page.write_data_js(data, out)
    text = out.read_text(encoding="utf-8")
    assert str(REPO_ROOT) not in text and str(Path.home()) not in text and "\\\\" not in text


def test_two_exports_of_one_store_are_identical(tmp_path):
    assert export_page.main(["--store", str(FIXTURE), "--out", str(tmp_path / "a.js")]) == 0
    assert export_page.main(["--store", str(FIXTURE), "--out", str(tmp_path / "b.js")]) == 0
    assert (tmp_path / "a.js").read_bytes() == (tmp_path / "b.js").read_bytes()
    assert read_data_js(tmp_path / "a.js") == collect(FIXTURE)


def test_missing_store_exits_1(tmp_path, capsys):
    assert export_page.main(["--store", str(tmp_path / "none.rl"), "--out", str(tmp_path / "x.js")]) == 1
    assert "does not exist" in capsys.readouterr().err


# The committed page

def test_committed_data_js_has_every_section():
    data = read_data_js(SITE / "data.js")
    assert set(data) >= {"store", "splits", "matrix", "benchmark_pairs", "folds", "coverage", "worked"}
    assert data["generated_by"] == "crosstalk/export_page.py" and data["worked"]


def test_page_loads_only_its_own_files():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    loaded = re.findall(r'<(?:script|link)[^>]+(?:src|href)="([^"]+)"', html)
    assert sorted(loaded) == ["app.js", "data.js", "style.css"]
    assert html.index('src="data.js"') < html.index('src="app.js"')


def test_every_element_app_js_looks_up_exists():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    script = (SITE / "app.js").read_text(encoding="utf-8")
    ids = set(re.findall(r'getElementById\("([^"]+)"\)', script)) | set(re.findall(r'querySelectorAll\("#([\w-]+)', script))
    assert ids and all(f'id="{name}"' in html for name in ids), ids
    assert ".innerHTML" not in script   # every string goes in through textContent


def test_page_wording():
    for path in SITE.iterdir():
        text = path.read_text(encoding="utf-8").lower()
        for word in FORBIDDEN:
            assert word not in text, (path.name, word)


def test_app_js_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run([node, "--check", str(SITE / "app.js")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
