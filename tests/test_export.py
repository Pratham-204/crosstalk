import functools
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from crosstalk import export_page
from crosstalk.build import build_store, collect_rows
from crosstalk.export_page import collect, read_data_js, relation
from crosstalk.check import PUBLISHED
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT, open_store, relate_version, run_file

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
    assert export_page.WORKED_DEFAULTS == [("esc50", "fsd50k_train"), ("audiocaps_test", "vggsound_train")]
    assert all("clotho" not in pair for pair in export_page.WORKED_DEFAULTS for pair in pair)
    assert [path["uid"] for path in data["worked"]][0] == "esc50:1-1001-A-0.wav"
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
    assert collect(copy, unions=export_page.FIXTURE_UNIONS)["store"]["fixture"] is False
    out = tmp_path / "data.js"
    export_page.write_data_js(data, out)
    text = out.read_text(encoding="utf-8")
    assert str(REPO_ROOT) not in text and str(Path.home()) not in text and "\\\\" not in text


def test_two_exports_of_one_store_are_identical(tmp_path):
    assert export_page.main(["--store", str(FIXTURE), "--out", str(tmp_path / "a" / "data.js")]) == 0
    assert export_page.main(["--store", str(FIXTURE), "--out", str(tmp_path / "b" / "data.js")]) == 0
    for folder in ("a", "b"):
        assert [p.name for p in (tmp_path / folder).iterdir()] == ["data.js"]
    assert (tmp_path / "a" / "data.js").read_bytes() == (tmp_path / "b" / "data.js").read_bytes()
    assert read_data_js(tmp_path / "a" / "data.js") == collect(FIXTURE)


def test_missing_store_exits_1(tmp_path, capsys):
    assert export_page.main(["--store", str(tmp_path / "none.rl"), "--out", str(tmp_path / "x.js")]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_relations_come_from_the_split_roles():
    assert relation("fsd50k_train", "esc50") == "contamination risk"
    assert relation("fsd50k_val", "esc50") == "validation overlap"
    assert relation("audioset_unbalanced", "audiocaps_val") == "validation overlap"
    assert relation("esc50", "fsd50k_eval") == "benchmark overlap"
    assert relation("esc50 (other folds)", "esc50") == "fold overlap"


def test_labels_inherited_and_inferred(data):
    youtube = data["matrix"]["youtube"]
    inherited = {(c["train_split"], c["eval_split"]) for c in youtube + data["matrix"]["freesound"] if c["inherited"]}
    assert inherited <= set(export_page.INHERITED) and ("wavcaps_as", "audioset_eval") in inherited
    assert set(export_page.INHERITED) == {("audioset_unbalanced", "audiocaps_test"),
                                          ("audioset_unbalanced", "audiocaps_val"), ("wavcaps_as", "audioset_eval")}
    for c in youtube:
        assert bool(c["inferred"]) == (c["train_split"] == "wavcaps_as" and c["level"] in ("start", "window"))
    assert not any(c["inferred"] for c in data["matrix"]["freesound"])
    assert {c["relation"] for c in data["folds"]} == {"fold overlap"}
    assert all(c["relation"] for c in data["benchmark_pairs"])


def test_every_figure_names_its_query(data):
    html = (SITE / "index.html").read_text(encoding="utf-8")
    on_page = set(re.findall(r'data-figure="([\w]+)"', html))
    assert on_page == set(data["figures"])
    for name, figure in data["figures"].items():
        assert (REPO_ROOT / figure["query_file"]).is_file(), name
        assert figure["command"] and str(REPO_ROOT) not in figure["command"], name
    assert "fixtures/tiny.rl" in data["figures"]["matrix_freesound"]["command"]
    assert re.fullmatch(r"[0-9a-f]{40}", data["commit"])
    assert data["relate_version"] == relate_version()   # the footer names the engine that exported
    script = (SITE / "app.js").read_text(encoding="utf-8")
    assert "query_file" in script and "Exported from Relate" in script


def test_no_names_in_site_data(tmp_path):
    """A3's raw samples name two uploaders; a store built from them and exported names neither."""
    rows_dir, store, out = tmp_path / "rows", tmp_path / "names.rl", tmp_path / "site" / "data.js"
    collect_rows(REPO_ROOT / "tests" / "data" / "freesound", rows_dir, "names",
                 datasets={"esc50", "us8k", "fsd50k", "clotho", "wavcaps_fs"})
    report = build_store(rows_dir, store, "names", work_dir=tmp_path / "import")
    assert report.nodes["Uploader"] == 2, "the samples must name uploaders, or this proves nothing"
    assert export_page.main(["--store", str(store), "--out", str(out), "--worked", "esc50:1-100032-A-0.wav"]) == 0
    files = [out] + [path for path in (tmp_path / "build" / "logs").rglob("*") if path.is_file()]
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        assert "alice" not in text and "bob_sound" not in text, path


def _view(data, name):
    (entry,) = [m for m in data["models"] if m["name"] == name]
    return entry


def test_model_view_per_model(data):
    assert [m["name"] for m in data["models"]] == ["M1", "M2"]   # M3 reports nothing, so it is in the strip only
    m1 = _view(data, "M1")
    esc50 = {b["benchmark"]: b for b in m1["benchmarks"]}["esc50"]
    assert (esc50["low"], esc50["high"], esc50["benchmark_size"], esc50["cleaned"]) == (2, 3, 5, False)
    assert {(r["edge_id"], r["train_split"]): r["affected"] for r in esc50["per_edge"]} == {
        (2, "fsd50k_train"): 2, (2, "fsd50k_val"): 0, (3, "wavcaps_fs"): 3, (4, "clotho_dev"): 0}
    assert [(x["metric"], x["caveat"]) for x in esc50["metrics"]] == [("accuracy", "Fixture caveat: zero-shot"), ("mAP", None)]
    edges = {(e["edge_id"], e["train_split"]): e for e in m1["edges"]}
    assert edges[(2, "fsd50k_train")]["counts_in_low"] and not edges[(3, "wavcaps_fs")]["counts_in_low"]
    assert edges[(2, "fsd50k_train")]["quote"].startswith("Fixture quote")
    assert m1["not_in_graph"] == [{"table_split": "freesound_unstated", "reason": "private crawl",
                                   "note": export_page.NOT_IN_GRAPH_NOTES["private crawl"]}]
    assert {(r["model"], r["edge"], r["target"]) for r in data["strip"]} == {
        ("M2", "APPLIED", "ub8k_esc50_vggsound"), ("M3", "APPLIED", "all_ac"), ("M3", "CLEANED_AGAINST", "esc50")}


def test_model_view_notes(data):
    edges = {(e["edge_id"], e["train_split"]): e for e in _view(data, "M2")["edges"]}
    assert edges[(11, "clotho_eval")]["successor"] and not edges[(10, "wavcaps_fs")]["successor"]
    assert edges[(12, "audioset_unbalanced")]["note"] == export_page.DOWNLOAD_NOTES["audioset"]
    assert edges[(10, "wavcaps_fs")]["note"] is None
    assert export_page._edge({"train_split": "wavcaps_as", "status": "confirmed", "coverage": "full", "edge_id": 1,
                              "exposure_type": "audio only", "quote": "q", "url": "u"})["note"] is None
    assert set(export_page.DOWNLOAD_NOTES) == {"audioset", "audiocaps", "vggsound"}


def test_worked_path_model_fields(data, tmp_path):
    on_path = data["worked"][0]["models"]
    assert on_path == [{"model": "M1", "benchmark": "esc50", "reports": True, "low": 2, "high": 3, "benchmark_size": 5},
                       {"model": "M2", "benchmark": "esc50", "reports": True, "low": 1, "high": 1, "benchmark_size": 5}]
    # Design s10 item 2: the reported number, the training statement, the overlap statement, the caveat and the
    # exposure type sit beside the count on the page, never as the opening line.
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    export_page.write_data_js(data, site / "data.js")
    dom = _rendered(site)
    worked = dom.split('id="worked-paths"', 1)[1].split("</section>", 1)[0]
    m1 = worked.split("M1 reports esc50", 1)[1].split("M2 reports esc50", 1)[0]
    for field in ("accuracy 90", "Fixture caveat: zero-shot", "Fixture quote: M1 trains on the FSD50K dev set.",
                  "audio and labels", "No statement on overlap in the paper"):
        assert field in m1, field
    assert "Fixture quote: M1 uses part of WavCaps FreeSound." in m1      # recording 1001 is in wavcaps_fs too
    assert "Fixture quote: M1 uses Clotho" not in m1                      # clotho_dev is not on this path
    assert worked.index("M1 reports esc50") < worked.index("Fixture quote: M1 trains")   # the count comes first


def test_reported_setting_shown(data, tmp_path):
    """The page puts a reported number's setting beside it, in the model detail and on the worked path."""
    shown = json.loads(json.dumps(data))
    for model in shown["models"]:
        for bench in model["benchmarks"]:
            for metric in bench["metrics"]:
                if (model["name"], bench["benchmark"]) == ("M1", "us8k"):
                    metric["setting"] = None   # a number with no setting
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    export_page.write_data_js(shown, site / "data.js")
    dom = _rendered(site)
    assert "accuracy 90 on ESC-50" in dom.split('id="worked-paths"', 1)[1].split("</section>", 1)[0]
    detail = dom.split('id="model-detail"', 1)[1]
    assert "Reported accuracy 90 on ESC-50" in detail and "Reported mAP 55 on ESC-50 linear probe" in detail
    assert "Reported accuracy 80" in detail and "accuracy 80 on" not in dom   # no setting, nothing after the number


def test_range_names(data, tmp_path, capsys):
    """Design s10 item 4: the two ends are "confirmed whole splits" and "all stated splits", never low and high."""
    from crosstalk import cli

    words = re.compile(r"\b(low|high)\b", re.I)
    assert cli.main(["model", "M1", "--store", str(FIXTURE)]) == 0
    assert cli.main(["model", "--store", str(FIXTURE)]) == 0
    with pytest.raises(SystemExit):
        cli.main(["model", "--help"])
    out = capsys.readouterr().out
    assert "confirmed whole splits" in out and "all stated splits" in out and not words.search(out)
    assert not words.search(export_page.RANGE_NOTE)
    html = re.sub(r"<[^>]+>", " ", (SITE / "index.html").read_text(encoding="utf-8"))
    assert "onfirmed whole splits" in " ".join(html.split()) and "all stated splits" in " ".join(html.split())
    assert not words.search(html)
    literals = re.findall(r'"((?:[^"\\]|\\.)*)"', (SITE / "app.js").read_text(encoding="utf-8"))
    assert not [text for text in literals if words.search(text)]
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    export_page.write_data_js(data, site / "data.js")
    shown = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", _rendered(site), flags=re.S))
    assert "through confirmed whole splits" in shown and "through all stated splits" in shown
    assert not words.search(shown)


def test_partial_marked(monkeypatch, tmp_path, capsys):
    """Plan B9, decision 3: the design's order, then Microsoft CLAP 2023 and GAMA marked partial everywhere."""
    from crosstalk import cli

    names = ["GAMA", "CAV-MAE", "Microsoft CLAP 2023", "LTU", "Pengi", "AudioLDM-L-Full", "Microsoft CLAP 2022", "Z"]
    assert sorted(names, key=export_page.model_order) == [
        "Pengi", "Microsoft CLAP 2022", "LTU", "AudioLDM-L-Full", "CAV-MAE", "Microsoft CLAP 2023", "GAMA", "Z"]
    assert export_page.PARTIAL_MODELS == {"Microsoft CLAP 2023", "GAMA"}
    # The fixture's models stand in: M2 marked partial, listed after M1 as GAMA follows the five.
    monkeypatch.setattr(export_page, "MODEL_ORDER", ("M2", "M1"))
    monkeypatch.setattr(export_page, "PARTIAL_MODELS", {"M2"})
    view = collect(FIXTURE)
    assert [(m["name"], m["partial"]) for m in view["models"]] == [("M2", True), ("M1", False)]
    assert export_page.model_names(FIXTURE) == ["M2", "M1"]
    assert cli.main(["model", "--store", str(FIXTURE)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("M2 (partial)") and export_page.PARTIAL_NOTE in out
    assert cli.main(["model", "m2", "--store", str(FIXTURE)]) == 0
    assert capsys.readouterr().out.splitlines()[:2] == ["M2 (partial)", "  " + export_page.PARTIAL_NOTE]
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    export_page.write_data_js(view, site / "data.js")
    dom = _rendered(site)
    assert '<option value="M2">M2 (partial)</option>' in dom and '<option value="M1">M1</option>' in dom
    table = dom.split('id="models-table"', 1)[1].split("</table>", 1)[0]
    assert table.index("M2") < table.index("M1") and table.count(">partial<") == 1


def test_unions_file_must_match_the_store(tmp_path):
    wrong = json.loads(export_page.FIXTURE_UNIONS.read_text(encoding="utf-8"))
    wrong["unions"][0]["high"] += 1
    path = tmp_path / "wrong.json"
    path.write_text(json.dumps(wrong), encoding="utf-8")
    with pytest.raises(export_page.ExportError, match="does not match"):
        collect(FIXTURE, unions=path)
    assert export_page.default_unions(FIXTURE) == export_page.FIXTURE_UNIONS
    assert export_page.default_unions(tmp_path / "x.rl") == export_page.REAL_UNIONS


def test_published_strip(data):
    assert [row["key"] for row in data["published"]] == [key for _, key, _, _ in PUBLISHED]
    by_key = {row["key"]: row for row in data["published"]}
    assert by_key["fsd50k_train x esc50 sound_id"]["relate"] == 2     # the fixture's own count, not the paper's
    assert by_key["fsd50k_train x esc50 sound_id"]["published"] == 399 and not by_key["fsd50k_train x esc50 sound_id"]["matches"]
    assert by_key["pengi fsd50k_train x esc50"]["relate"] == 0   # the fixture has no Pengi
    pair = [c for c in data["benchmark_pairs"] if (c["train_split"], c["eval_split"], c["level"]) == ("fsd50k_eval", "esc50", "sound_id")]
    assert by_key["fsd50k_eval x esc50 sound_id"]["relate"] == (pair[0]["eval_items_affected"] if pair else 0)


def test_cell_clips_list_query_07_and_withhold_clotho(data):
    clips = data["cell_clips"]
    assert clips["wavcaps_fs|esc50"] == {"clips": ["esc50:1-1001-A-0.wav", "esc50:2-1001-B-0.wav", "esc50:3-1003-A-5.wav"],
                                         "total": 3, "withheld": None}
    assert clips["fsd50k_train|clotho_eval"]["clips"] == [] and clips["fsd50k_train|clotho_eval"]["withheld"]
    cells = data["matrix"]["freesound"] + data["matrix"]["youtube"]
    for cell in cells:
        entry = clips[f"{cell['train_split']}|{cell['eval_split']}"]
        if entry["total"] is not None and cell["level"] in ("sound_id", "video"):
            assert entry["total"] == cell["eval_items_affected"], cell
    assert all(len(entry["clips"]) <= export_page.CLIP_SAMPLE for entry in clips.values())


def test_rows_are_relate_output(data):
    """The exported rows are what the named query files return, run directly with run_file."""
    conn = open_store(FIXTURE)
    try:
        direct = {name: [dict(row) for rows in run_file(conn, REPO_ROOT / "queries" / name) for row in rows]
                  for name in ("01-matrix-freesound.cypher", "02-matrix-youtube.cypher", "09-fold-overlap.cypher",
                               "08-benchmark-overlap.cypher")}
        coverage = [[dict(row) for row in rows] for rows in run_file(conn, REPO_ROOT / "queries" / "05-exclusion-coverage.cypher")]
        model = [[dict(row) for row in rows] for rows in run_file(conn, REPO_ROOT / "queries" / "06-model-exposure.cypher",
                                                                  {"model": None})]
    finally:
        conn.close()

    def keyed(rows):
        return sorted(tuple(row[key] for key in export_page.CELL_KEYS) for row in rows)

    assert keyed(data["matrix"]["freesound"]) == keyed(direct["01-matrix-freesound.cypher"])
    assert keyed(data["matrix"]["youtube"]) == keyed(direct["02-matrix-youtube.cypher"])
    assert keyed(data["folds"]) == keyed(direct["09-fold-overlap.cypher"])
    assert keyed(data["benchmark_pairs"]) == keyed(direct["08-benchmark-overlap.cypher"])
    assert sorted(map(json.dumps, data["coverage"]["wavcaps"])) == sorted(json.dumps(r) for r in coverage[0])
    assert data["coverage"]["dcase"] == sorted(coverage[1], key=lambda r: r["eval_split"])
    unions = sorted((b["low"], b["high"], m["name"], b["benchmark"]) for m in data["models"] for b in m["benchmarks"])
    assert unions == sorted((r["low"], r["high"], r["model"], r["benchmark"]) for r in model[1])
    per_edge = sorted((m["name"], b["benchmark"], r["edge_id"], r["train_split"], r["affected"])
                      for m in data["models"] for b in m["benchmarks"] for r in b["per_edge"])
    assert per_edge == sorted((r["model"], r["benchmark"], r["edge_id"], r["train_split"], r["affected"]) for r in model[0])
    assert data["strip"] == model[2]


def test_export_writes_no_path_page(tmp_path):
    out = tmp_path / "site" / "data.js"
    assert export_page.main(["--store", str(FIXTURE), "--out", str(out)]) == 0
    assert list(out.parent.iterdir()) == [out]
    data = read_data_js(out)
    assert "path_view" not in data and "path_view" not in data["figures"]
    assert data["worked"][0]["uid"] == "esc50:1-1001-A-0.wav"
    assert {row["source_id"] for row in data["worked"][0]["paths"]} == {"1001"}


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
        if path.is_dir():   # vendor/ holds a .wasm binary and subgraph/ is data; tests/test_query_page.py reads both
            continue
        text = path.read_text(encoding="utf-8").lower()
        for word in FORBIDDEN:
            assert word not in text, (path.name, word)


def test_app_js_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run([node, "--check", str(SITE / "app.js")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_page_has_no_fetch():
    """The findings page reads its data from disk without fetching additional resources."""
    for name in ("index.html", "app.js", "data.js", "style.css"):
        text = (SITE / name).read_text(encoding="utf-8")
        for call in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "import(", "sendBeacon"):
            assert call not in text, (name, call)
    assert "<iframe" not in (SITE / "index.html").read_text(encoding="utf-8")
    assert not (SITE / "path.html").exists()


def test_site_carries_no_gpl_notice():
    for path in SITE.rglob("*"):
        if path.is_file() and "vendor" not in path.relative_to(SITE).parts:
            text = path.read_bytes().lower()
            assert b"gnu general public license" not in text and b"gpl-3.0" not in text, path


def _browsers() -> list[str]:
    """Every Chromium-based browser found, Chrome first. An installed browser may still render nothing."""
    names = ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge")
    candidates = [shutil.which(name) for name in names]
    candidates += [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                   r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                   r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                   r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    found: list[str] = []
    for candidate in candidates:
        if candidate and os.path.exists(candidate) and os.path.normcase(os.path.realpath(candidate)) not in {
                os.path.normcase(os.path.realpath(seen)) for seen in found}:
            found.append(candidate)
    return found


def _rendered(site: Path) -> str:
    """The page's DOM from the first browser that prints one. An empty dump says the browser did not render, not
    that the page is wrong, so the test skips (naming each browser) when every browser prints nothing."""
    browsers = _browsers()
    if not browsers:
        pytest.skip("no Chromium-based browser to render the page")
    for browser in browsers:
        result = subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--dump-dom",
                                 (site / "index.html").as_uri()], capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=120)
        if result.stdout.strip():
            return result.stdout
    pytest.skip("no browser printed a DOM: " + ", ".join(Path(b).name for b in browsers))


def test_tier2_group_only_with_data(tmp_path, data):
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<section id="tier2"[^>]*hidden', html)
    assert "tier 1 and 1b only" in (SITE / "app.js").read_text(encoding="utf-8")
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    export_page.write_data_js(data, site / "data.js")
    without = _rendered(site)
    assert "tier 1 and 1b only" in without and re.search(r'<section id="tier2"[^>]*hidden', without)
    rows = [{"eval_split": "esc50", "train": ["fsd50k_train"], "eval_items_affected": 1, "eval_recordings": 1}]
    export_page.write_data_js({**data, "tier2": {"rows": rows}}, site / "data.js")
    with_tier2 = _rendered(site)
    assert "tier 1 and 1b only" not in with_tier2 and not re.search(r'<section id="tier2"[^>]*hidden', with_tier2)
    assert "fsd50k_train" in with_tier2.split('id="tier2"', 1)[1]


# Tier 2 in the page data -----------------------------------------------------------------------------------------
FIXTURE_CLASS_MAP = REPO_ROOT / "fixtures" / "tiny" / "class_map.csv"
DEV = ["fsd50k_train", "fsd50k_val"]


def test_tier2_rows_when_the_query_and_a_class_map_exist():
    exported = collect(FIXTURE, class_map=FIXTURE_CLASS_MAP)
    assert exported["tier2"] == {"rows": [
        {"eval_split": "esc50", "train": DEV, "eval_items_affected": 1, "eval_recordings": 1,
         "eval_items_no_uploader": 2},
        {"eval_split": "us8k", "train": DEV, "eval_items_affected": 0, "eval_recordings": 0,
         "eval_items_no_uploader": 0}]}


def test_no_tier2_without_a_class_map_or_the_query(data, monkeypatch, tmp_path):
    assert "tier2" not in data    # a fixture export names no class map: class_map.csv is about the real classes
    assert export_page.default_class_map(FIXTURE) is None
    assert export_page.default_class_map(REPO_ROOT / "data" / "crosstalk.rl") == REPO_ROOT / "class_map.csv"
    with pytest.raises(export_page.ExportError, match="class map"):
        collect(FIXTURE, class_map=tmp_path / "nowhere.csv")
    monkeypatch.setattr(export_page.tier2, "QUERY", tmp_path / "04-gone.cypher")
    assert "tier2" not in collect(FIXTURE, class_map=FIXTURE_CLASS_MAP)


def test_tier2_names_query_04_and_the_command_that_runs_it(data):
    assert data["figures"]["tier2"] == {"query_file": "queries/04-uploader-hop.cypher",
                                        "command": "crosstalk check --store fixtures/tiny.rl --only tier2"}
    html = (SITE / "index.html").read_text(encoding="utf-8")
    section = html.split('<section id="tier2"', 1)[1].split("</section>", 1)[0]
    assert 'data-figure="tier2"' in section
    assert "risk signal" in section and "not a shared recording" in section and "floor" in section
    assert "UrbanSound8K" in section and "uploader" in section


def test_committed_page_data_holds_the_checked_tier2_numbers():
    rows = {row["eval_split"]: row for row in read_data_js(SITE / "data.js")["tier2"]["rows"]}
    assert set(rows) == {"esc50", "us8k"}
    for eval_split, clips, recordings, _ in export_page.TIER2:
        row = rows[eval_split]
        assert (row["train"], row["eval_items_affected"], row["eval_recordings"]) == (DEV, clips, recordings)
        assert isinstance(row["eval_items_no_uploader"], int)
    assert set(rows["esc50"]) == {"eval_split", "train", "eval_items_affected", "eval_recordings",
                                  "eval_items_no_uploader"}


def test_tier2_section_shows_the_rows_the_floor_and_the_provenance(tmp_path):
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    export_page.write_data_js(collect(FIXTURE, class_map=FIXTURE_CLASS_MAP), site / "data.js")
    section = _rendered(site).split('id="tier2"', 1)[1].split("</section>", 1)[0]
    assert "hidden" not in section.split(">", 1)[0]
    assert "fsd50k_train, fsd50k_val" in section and "clips with no known uploader" in section
    assert "queries/04-uploader-hop.cypher" in section
    assert "crosstalk check --store fixtures/tiny.rl --only tier2" in section


CLOTHO_SPLITS = sorted(name for name, info in SPLITS.items() if info.dataset == "clotho")


def _clotho_clips_beside(store: Path, uid: str) -> list[str]:
    conn = open_store(store)
    try:
        rows = conn.execute("MATCH (:Clip {uid: $uid})-[:CUT_FROM]->(:Recording)<-[:CUT_FROM]-(t:Clip)-[:IN_SPLIT]->"
                            "(s:Split) WHERE s.name IN $splits RETURN DISTINCT t.uid AS uid",
                            {"uid": uid, "splits": CLOTHO_SPLITS}).fetchall()
    finally:
        conn.close()
    return sorted(row["uid"] for row in rows)


def _refused(capsys, tmp_path, argv: list[str], hidden: list[str]) -> str:
    out = tmp_path / "site" / "data.js"
    assert export_page.main(["--store", str(FIXTURE), "--out", str(out)] + argv) == 1
    err = capsys.readouterr().err
    (line,) = [line for line in err.splitlines() if line.startswith("crosstalk export_page: ")]
    logs = [path.read_text(encoding="utf-8") for path in (tmp_path / "build" / "logs").rglob("*") if path.is_file()]
    for uid in hidden:
        assert uid not in err and all(uid not in text for text in logs)
    assert not out.parent.exists() or not any(out.parent.iterdir())
    return line


def test_worked_path_beside_a_clotho_clip_is_refused(capsys, tmp_path):
    hidden = _clotho_clips_beside(FIXTURE, "fsd50k_train:1004")
    assert len(hidden) == 1, "the fixture must put a Clotho clip on this recording, or this proves nothing"
    line = _refused(capsys, tmp_path, ["--worked", "fsd50k_train:1004"], hidden)
    assert "fsd50k_train:1004" in line and "1 clip of a Clotho split" in line


def test_worked_path_on_a_clotho_clip_is_refused(capsys, tmp_path):
    (clotho_uid,) = _clotho_clips_beside(FIXTURE, "fsd50k_train:1004")
    line = _refused(capsys, tmp_path, ["--worked", clotho_uid], [clotho_uid])
    assert "worked path 1" in line and "clip of a Clotho split" in line


def test_missing_clotho_clip_is_reported_by_position(capsys, tmp_path):
    filename = "synthetic-missing-file.wav"
    args = ["--worked", "esc50:5-1099-A-9.wav", "--worked", f"clotho_eval:{filename}"]
    line = _refused(capsys, tmp_path, args, [filename])
    assert "worked path 2: no such clip" in line


SHIPPED = REPO_ROOT / "data" / "crosstalk.rl"


@functools.lru_cache(maxsize=None)
def _store_counts(store: Path) -> tuple[int, int]:
    conn = open_store(store)
    try:
        nodes = conn.execute("MATCH (n) RETURN count(n) AS n").fetchall()[0]["n"]
        edges = conn.execute("MATCH ()-[r]->() RETURN count(r) AS n").fetchall()[0]["n"]
    finally:
        conn.close()
    return nodes, edges


def store_mismatches(data_js: Path, store: Path = SHIPPED) -> list[str]:
    """How the store section of a data.js differs from `store`: file name, SHA-256, node and relationship counts."""
    section = read_data_js(data_js)["store"]
    nodes, edges = _store_counts(store)
    wanted = {"file": store.name, "sha256": export_page._sha256(store), "nodes": nodes, "relationships": edges,
              "fixture": False}
    return [f"store.{key} is {section.get(key)!r}, but {store.name} gives {value!r}"
            for key, value in wanted.items() if section.get(key) != value]


def test_committed_data_js_was_exported_from_the_shipped_store():
    assert store_mismatches(SITE / "data.js") == []


def test_store_check_reports_a_data_js_from_another_store(tmp_path):
    text = (SITE / "data.js").read_text(encoding="utf-8")
    digest = read_data_js(SITE / "data.js")["store"]["sha256"]
    changed = digest[:-1] + ("0" if digest[-1] != "0" else "1")
    copy = tmp_path / "data.js"
    copy.write_text(text.replace(f'"sha256": "{digest}"', f'"sha256": "{changed}"'), encoding="utf-8", newline="\n")
    assert store_mismatches(copy) == [f"store.sha256 is {changed!r}, but crosstalk.rl gives {digest!r}"]


def test_export_reads_the_shipped_store_by_default(tmp_path):
    out = tmp_path / "site" / "data.js"
    assert export_page.main(["--out", str(out)]) == 0
    assert store_mismatches(out) == []
    fresh = read_data_js(out)
    committed = read_data_js(SITE / "data.js")
    assert fresh["worked"] == committed["worked"]
    for data in (fresh, committed):
        assert "path_view" not in data and "path_view" not in data["figures"]
