import csv
import json
import os
import shutil
from pathlib import Path

import pytest

from crosstalk import build
from crosstalk.build import BuildReport, build_store, collect_rows
from crosstalk.check import GROUPS, CheckResult
from crosstalk.schema import SPLITS, CanonicalRow
from crosstalk.store import open_store

REPO = Path(__file__).resolve().parent.parent
FIXTURE_ROWS = REPO / "fixtures" / "tiny" / "rows"
FREESOUND_SAMPLES = REPO / "tests" / "data" / "freesound"
EXPECTED = REPO / "fixtures" / "tiny" / "expected.json"
UNIONS = REPO / "fixtures" / "tiny" / "model_unions.json"
MODELS = REPO / "fixtures" / "tiny" / "models.csv"
SPLIT_MAP = REPO / "models" / "split_map.csv"

# What the 16 fixture cases imply: 25 rows, one dropped by the core rule (video F).
FIXTURE_NODES = {"Split": 18, "Clip": 24, "Recording": 6, "Video": 5, "Uploader": 2, "ExclusionList": 4}
FIXTURE_EDGES = {"IN_SPLIT": 24, "CUT_FROM": 13, "FROM_VIDEO": 10, "UPLOADED_BY": 4, "LISTS": 2}


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> tuple[Path, BuildReport]:
    folder = tmp_path_factory.mktemp("fixture_store")
    store = folder / "tiny.rl"
    report = build_store(FIXTURE_ROWS, store, "fixture")
    return store, report


def query(store: Path, text: str, params: dict | None = None) -> list[dict]:
    conn = open_store(store)
    try:
        return conn.execute(text, params or {}).fetchall()
    finally:
        conn.close()


def log_events(folder: Path) -> list[dict]:
    return [json.loads(line) for path in (folder / "build" / "logs").iterdir()
            for line in path.read_text(encoding="utf-8").splitlines()]


def test_fixture_counts(built):
    store, report = built
    assert report.nodes == FIXTURE_NODES
    assert report.edges == FIXTURE_EDGES
    assert report.store_bytes == store.stat().st_size > 0
    counted = {row["label"]: row["n"] for row in query(store, "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS n")}
    assert counted == FIXTURE_NODES


def test_all_splits_have_nodes(built):
    store, _ = built
    rows = query(store, "MATCH (s:Split) RETURN s.name AS name, s.size AS size, s.role AS role, s.family AS family, "
                        "s.matrix_row AS matrix_row, s.matrix_col AS matrix_col")
    by_name = {row["name"]: row for row in rows}
    assert set(by_name) == set(SPLITS)
    assert by_name["audioset_balanced"]["size"] == 0
    for name, info in SPLITS.items():
        row = by_name[name]
        assert (row["role"], row["family"], row["matrix_row"], row["matrix_col"]) == (
            info.role, info.family, info.matrix_row, info.matrix_col), name


def test_split_sizes_from_all_rows(built):
    store, _ = built
    expected = dict.fromkeys(SPLITS, 0)
    for path in FIXTURE_ROWS.glob("*.csv"):
        if path.name == "lists.csv":
            continue
        with open(path, encoding="utf-8", newline="") as handle:
            for record in csv.DictReader(handle):
                expected[record["split"]] += 1
    sizes = {row["name"]: row["size"] for row in query(store, "MATCH (s:Split) RETURN s.name AS name, s.size AS size")}
    assert sizes == expected
    assert sum(sizes.values()) == 25


def test_core_rule(built):
    store, _ = built
    assert query(store, "MATCH (c:Clip) WHERE c.uid = 'audioset_unbalanced:fixtureVidF_10' RETURN c.uid AS uid") == []
    assert query(store, "MATCH (v:Video) WHERE v.ytid = 'fixtureVidF' RETURN v.ytid AS ytid") == []
    kept = query(store, "MATCH (c:Clip)-[:IN_SPLIT]->(s:Split) WHERE s.name = 'audioset_unbalanced' RETURN c.uid AS uid")
    assert kept == [{"uid": "audioset_unbalanced:fixtureVidC_0"}]
    assert query(store, "MATCH (s:Split) WHERE s.name = 'audioset_unbalanced' RETURN s.size AS size") == [{"size": 2}]


def test_empty_start_imports_as_null(built):
    store, _ = built
    rows = query(store, "MATCH (c:Clip) WHERE c.split = 'wavcaps_as' RETURN c.uid AS uid, c.start_s AS start_s ORDER BY uid")
    assert rows == [
        {"uid": "wavcaps_as:YfixtureVidA.wav", "start_s": 30},
        {"uid": "wavcaps_as:YfixtureVidB.wav", "start_s": None},
    ]
    assert query(store, "MATCH (c:Clip) WHERE c.uid = 'audioset_unbalanced:fixtureVidC_0' RETURN c.start_s AS s") == [{"s": 0}]


def test_clip_and_edge_properties(built):
    store, _ = built
    clip = query(store, "MATCH (c:Clip)-[:CUT_FROM]->(r:Recording) WHERE c.uid = 'esc50:2-1001-B-0.wav' "
                        "RETURN c.dataset AS dataset, c.split AS split, c.clip_id AS clip_id, c.label AS label, "
                        "c.fold AS fold, r.fsid AS fsid")
    assert clip == [{"dataset": "esc50", "split": "esc50", "clip_id": "2-1001-B-0.wav", "label": "dog", "fold": 2, "fsid": 1001}]
    uploaded = query(store, "MATCH (r:Recording)-[e:UPLOADED_BY]->(u:Uploader) RETURN r.fsid AS fsid, e.source AS source, "
                            "u.key AS key ORDER BY fsid, source")
    assert uploaded == [
        {"fsid": 1001, "source": "esc50", "key": "a1a1a1a1a1a1"},
        {"fsid": 1001, "source": "fsd50k", "key": "a1a1a1a1a1a1"},
        {"fsid": 1002, "source": "fsd50k", "key": "b2b2b2b2b2b2"},
        {"fsid": 1005, "source": "esc50", "key": "a1a1a1a1a1a1"},
    ]
    lists = query(store, "MATCH (l:ExclusionList) OPTIONAL MATCH (l)-[:LISTS]->(r:Recording) "
                         "RETURN l.name AS name, l.owner AS owner, r.fsid AS fsid ORDER BY name")
    assert lists == [
        {"name": "all_ac", "owner": "WavCaps", "fsid": None},
        {"name": "dcase2024", "owner": "DCASE 2024", "fsid": 1004},
        {"name": "test_ac", "owner": "WavCaps", "fsid": None},
        {"name": "ub8k_esc50_vggsound", "owner": "WavCaps", "fsid": 1001},
    ]


def test_rebuild_over_existing_store(tmp_path):
    store = tmp_path / "again.rl"
    first = build_store(FIXTURE_ROWS, store, "one")
    second = build_store(FIXTURE_ROWS, store, "two")
    assert first.nodes == second.nodes == FIXTURE_NODES
    assert [path.name for path in tmp_path.iterdir() if path.name.startswith("again")] == ["again.rl"]
    assert query(store, "MATCH (c:Clip) RETURN count(c) AS n") == [{"n": 24}]


def test_list_edges_only_to_present_sources(tmp_path):
    rows_dir = tmp_path / "rows"
    shutil.copytree(FIXTURE_ROWS, rows_dir)
    with open(rows_dir / "lists.csv", "a", encoding="utf-8", newline="") as handle:
        handle.write("all_ac,WavCaps,freesound,7777\nall_ac,WavCaps,youtube,fixtureVidZ\n")
    report = build_store(rows_dir, tmp_path / "lists.rl", "lists")
    assert report.edges["LISTS"] == 2
    assert report.nodes["Recording"] == 6 and report.nodes["Video"] == 5
    missing = [event for event in log_events(tmp_path) if event["event"] == "list_items_without_node"]
    assert [(event["list_name"], event["items"]) for event in missing] == [("all_ac", 2)]


def test_ids_that_look_like_numbers_stay_text(tmp_path):
    """relate import guesses an ID column's type from its first rows, so all-digit keys must not turn into ints."""
    rows_dir = tmp_path / "rows"
    rows_dir.mkdir()
    numeric_key = "123456789012"
    with open(rows_dir / "esc50.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CanonicalRow._fields)
        writer.writerow(("esc50", "esc50", "1-5-A-0.wav", "freesound", "5", "", "dog", 1, numeric_key))
        writer.writerow(("esc50", "esc50", "1-6-A-0.wav", "freesound", "6", "", "dog", 1, "a1a1a1a1a1a1"))
    with open(rows_dir / "audioset.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CanonicalRow._fields)
        writer.writerow(("audioset", "audioset_eval", "12345678901_30", "youtube", "12345678901", 30, "/m/0bt9lr", "", ""))
        writer.writerow(("audioset", "audioset_eval", "fixtureVidA_30", "youtube", "fixtureVidA", 30, "/m/0bt9lr", "", ""))
    with open(rows_dir / "lists.csv", "w", encoding="utf-8", newline="") as handle:
        handle.write("list_name,owner,family,source_id\nall_ac,WavCaps,youtube,12345678901\n")
    store = tmp_path / "digits.rl"
    report = build_store(rows_dir, store, "digits")
    assert report.edges == {"IN_SPLIT": 4, "CUT_FROM": 2, "FROM_VIDEO": 2, "UPLOADED_BY": 2, "LISTS": 1}
    assert query(store, "MATCH (u:Uploader) RETURN u.key AS key ORDER BY key") == [{"key": numeric_key}, {"key": "a1a1a1a1a1a1"}]
    assert query(store, "MATCH (:ExclusionList)-[:LISTS]->(v:Video) RETURN v.ytid AS ytid") == [{"ytid": "12345678901"}]
    assert query(store, "MATCH (c:Clip) WHERE c.uid = 'audioset_eval:12345678901_30' RETURN c.clip_id AS clip_id") == [{"clip_id": "12345678901_30"}]


def test_no_names_in_outputs(tmp_path):
    rows_dir, work_dir, store = tmp_path / "rows", tmp_path / "import", tmp_path / "names.rl"
    collect_rows(FREESOUND_SAMPLES, rows_dir, "names", datasets={"esc50", "us8k", "fsd50k", "clotho", "wavcaps_fs"})
    report = build_store(rows_dir, store, "names", work_dir=work_dir)
    assert report.nodes["Uploader"] == 2, "the samples must name uploaders, or this proves nothing"
    files = [path for folder in (rows_dir, work_dir, tmp_path / "build" / "logs") for path in folder.rglob("*") if path.is_file()]
    assert len(files) >= 12
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        assert "alice" not in text and "bob_sound" not in text, path
    properties = query(store, "MATCH (n) UNWIND keys(n) AS k RETURN DISTINCT labels(n)[0] AS label, k ORDER BY label, k")
    assert {"label": "Uploader", "k": "key"} in properties
    checked = 0
    for entry in properties:
        values = query(store, f"MATCH (n:{entry['label']}) RETURN DISTINCT n.{entry['k']} AS v")
        for value in values:
            if isinstance(value["v"], str):
                checked += 1
                assert "alice" not in value["v"].lower() and "bob_sound" not in value["v"].lower(), entry
    assert checked > 30
    for edge in query(store, "MATCH ()-[e:UPLOADED_BY]->() RETURN DISTINCT e.source AS v"):
        assert "alice" not in edge["v"].lower() and "bob_sound" not in edge["v"].lower()


def test_main_builds_from_rows(tmp_path):
    store = tmp_path / "cli.rl"
    assert build.main(["--rows", str(FIXTURE_ROWS), "--out", str(store)]) == 0
    assert query(store, "MATCH (s:Split) RETURN count(s) AS n") == [{"n": 18}]
    assert any(event["event"] == "import_done" for event in log_events(tmp_path))


def test_held_store_message_and_store_unchanged(tmp_path, monkeypatch):
    store = tmp_path / "held.rl"
    build_store(FIXTURE_ROWS, store, "first")
    before = store.read_bytes()

    def refuse(src, dst):
        raise PermissionError(13, "The process cannot access the file because it is being used by another process")

    monkeypatch.setattr(build.os, "replace", refuse)
    with pytest.raises(build.BuildError, match="stop crosstalk serve first"):
        build_store(FIXTURE_ROWS, store, "second")
    assert store.read_bytes() == before
    assert [path.name for path in tmp_path.iterdir() if path.name.startswith("held")] == ["held.rl"]
    assert any(event["event"] == "store_held" for event in log_events(tmp_path))


def test_bad_rows_fail_the_build_and_keep_the_old_store(tmp_path):
    rows_dir = tmp_path / "rows"
    shutil.copytree(FIXTURE_ROWS, rows_dir)
    store = tmp_path / "kept.rl"
    build_store(rows_dir, store, "good")
    before = store.read_bytes()
    (rows_dir / "esc50.csv").write_text("not,the,canonical,header\n1,2,3,4\n", encoding="utf-8")
    with pytest.raises(build.BuildError, match="header"):
        build_store(rows_dir, store, "bad")
    assert store.read_bytes() == before


def test_one_build_lists_both_recordings_and_videos(tmp_path):
    """The full build has list items of both families. relate import takes one header per file group."""
    rows_dir = tmp_path / "rows"
    shutil.copytree(FIXTURE_ROWS, rows_dir)
    with open(rows_dir / "lists.csv", "a", encoding="utf-8", newline="") as handle:
        handle.write("all_ac,WavCaps,youtube,fixtureVidA\n")
    store = tmp_path / "both.rl"
    report = build_store(rows_dir, store, "both")
    assert report.edges["LISTS"] == 3
    assert query(store, "MATCH (l:ExclusionList)-[:LISTS]->(:Recording) RETURN l.name AS name ORDER BY name") == [
        {"name": "dcase2024"}, {"name": "ub8k_esc50_vggsound"}]
    assert query(store, "MATCH (l:ExclusionList)-[:LISTS]->(v:Video) RETURN l.name AS name, v.ytid AS ytid") == [
        {"name": "all_ac", "ytid": "fixtureVidA"}]


def checked_build(tmp_path: Path, *references: object) -> int:
    """`build.main` on the fixture rows and the fixture model table, with these references named."""
    return build.main(["--rows", str(FIXTURE_ROWS), "--out", str(tmp_path / "out.rl"), "--models", str(MODELS),
                       "--split-map", str(SPLIT_MAP), *map(str, references)])


def test_build_checks_the_new_store_against_both_references(tmp_path, capsys):
    assert checked_build(tmp_path, "--expected", EXPECTED, "--unions", UNIONS) == 0
    out = capsys.readouterr().out
    assert "PASS matrix fsd50k_train x esc50 sound_id relate=2 recount=2" in out
    assert "PASS models M1 x esc50 high relate=3 unions=3" in out
    assert "63 passed, 0 failed" in out                    # 35 matrix and coverage lines, 28 model lines
    assert "published" not in out                           # published numbers are about the real data
    fresh = json.loads((tmp_path / "build" / "model_unions.json").read_text(encoding="utf-8"))
    assert fresh["per_edge"] == json.loads(UNIONS.read_text(encoding="utf-8"))["per_edge"]
    events = {(event["event"], event.get("same")) for event in log_events(tmp_path)}
    assert ("recount_compared", True) in events and ("recount_skipped", None) in events   # no --raw, so no cells recount


def test_build_fails_on_failed_check(tmp_path, capsys):
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    (cell,) = [c for c in expected["cells"]
               if (c["train_split"], c["eval_split"], c["level"]) == ("fsd50k_train", "esc50", "sound_id")]
    cell["eval_items_affected"] += 1
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps(expected), encoding="utf-8")
    assert checked_build(tmp_path, "--expected", wrong) == 1
    captured = capsys.readouterr()
    assert "FAIL matrix fsd50k_train x esc50 sound_id relate=2 recount=3" in captured.out
    assert "34 passed, 1 failed" in captured.out
    assert "1 check failed" in captured.err
    assert query(tmp_path / "out.rl", "MATCH (s:Split) RETURN count(s) AS n") == [{"n": 18}]   # kept, to look at
    assert checked_build(tmp_path, "--expected", EXPECTED) == 0      # the same build with the right file
    assert "35 passed, 0 failed" in capsys.readouterr().out


def test_build_fails_when_its_own_model_recount_differs_from_the_named_file(tmp_path, capsys):
    unions = json.loads(UNIONS.read_text(encoding="utf-8"))
    assert unions["dropped"]
    unions["dropped"] = []                # Relate holds no dropped rows, so every check line still passes
    named = tmp_path / "named.json"
    named.write_text(json.dumps(unions), encoding="utf-8")
    assert checked_build(tmp_path, "--unions", named) == 1
    captured = capsys.readouterr()
    assert "28 passed, 0 failed" in captured.out
    assert "model_unions.json differs from" in captured.err.replace("\\", "/") and "named.json" in captured.err
    assert ("recount_compared", False) in {(event["event"], event.get("same")) for event in log_events(tmp_path)}


def test_build_refuses_a_reference_where_it_writes_its_own_recount(tmp_path, capsys):
    (tmp_path / "build").mkdir()
    shutil.copy(UNIONS, tmp_path / "build" / "model_unions.json")
    with pytest.raises(SystemExit):
        checked_build(tmp_path, "--unions", Path("build") / "model_unions.json")
    assert "is where the build writes its own recount" in capsys.readouterr().err
    assert not (tmp_path / "out.rl").exists()                # refused before anything was built


def test_build_refuses_a_reference_file_that_is_missing(tmp_path, capsys):
    with pytest.raises(SystemExit):
        checked_build(tmp_path, "--expected", tmp_path / "nowhere.json")
    assert "nowhere.json is not a file" in capsys.readouterr().err and not (tmp_path / "out.rl").exists()


def committed_references(tmp_path: Path) -> None:
    """Lay the fixture's files out under the cwd the way the repository holds the real ones."""
    for source, target in ((EXPECTED, "oracle/expected.json"), (UNIONS, "oracle/model_unions.json"),
                           (MODELS, "models/models.csv"), (SPLIT_MAP, "models/split_map.csv")):
        (tmp_path / target).parent.mkdir(exist_ok=True)
        shutil.copy(source, tmp_path / target)


def test_a_build_from_the_default_rows_folder_uses_the_committed_references(tmp_path, capsys):
    committed_references(tmp_path)
    shutil.copytree(FIXTURE_ROWS, tmp_path / "build" / "rows")
    assert build.main(["--out", str(tmp_path / "out.rl")]) == 1      # fixture rows cannot match published numbers
    out = capsys.readouterr().out
    assert "PASS matrix fsd50k_train x esc50 sound_id relate=2 recount=2" in out
    assert "PASS models M1 x esc50 high relate=3 unions=3" in out
    assert "FAIL published wavcaps_as x audiocaps_test video relate=0 published=173" in out
    assert "FAIL tier2 fsd50k_train+fsd50k_val x esc50 relate=1 recon=283" in out
    assert "63 passed, 19 failed" in out                    # the 15 published and 4 tier 2 lines fail on fixture rows


def test_a_build_from_named_rows_leaves_the_committed_references_alone(tmp_path, capsys):
    committed_references(tmp_path)
    assert build.main(["--rows", str(FIXTURE_ROWS), "--out", str(tmp_path / "out.rl")]) == 0
    out = capsys.readouterr().out
    assert "PASS " not in out and "FAIL " not in out and "no checks run" in out
    assert not (tmp_path / "build" / "model_unions.json").exists()


def real_layout(tmp_path: Path) -> Path:
    """The fixture laid out as the real rows and their references are, with a shipped store already in place."""
    committed_references(tmp_path)
    shutil.copytree(FIXTURE_ROWS, tmp_path / "build" / "rows")
    shipped = tmp_path / "data" / "crosstalk.rl"
    shipped.parent.mkdir()
    shipped.write_bytes(b"old store")
    return shipped


def every_line_passes(monkeypatch) -> None:
    """Stand in for the check with one passing line in every group.

    No fixture build passes the real check, because the published numbers are about the real data.
    """
    lines = [CheckResult(group, f"{group} line", 1, 1, "recount", True) for group in GROUPS]
    monkeypatch.setattr(build, "run_checks", lambda *args, **kwargs: lines)


def test_a_real_build_that_passes_every_check_packages_the_store(tmp_path, monkeypatch, capsys):
    shipped = real_layout(tmp_path)
    every_line_passes(monkeypatch)
    assert build.main(["--out", str(tmp_path / "out.rl")]) == 0
    assert shipped.read_bytes() == (tmp_path / "out.rl").read_bytes()
    megabytes = f"{shipped.stat().st_size / 1e6:.1f}"
    assert capsys.readouterr().out.splitlines()[-1] == f"packaged data/crosstalk.rl ({megabytes} MB)"


def test_a_real_build_with_a_failed_check_keeps_the_shipped_store(tmp_path, capsys):
    shipped = real_layout(tmp_path)
    assert build.main(["--out", str(tmp_path / "out.rl")]) == 1      # the published lines fail on fixture rows
    assert shipped.read_bytes() == b"old store"
    assert "packaged" not in capsys.readouterr().out


def test_a_real_build_whose_recount_differs_keeps_the_shipped_store(tmp_path, monkeypatch, capsys):
    shipped = real_layout(tmp_path)
    reference = tmp_path / "oracle" / "model_unions.json"
    unions = json.loads(reference.read_text(encoding="utf-8"))
    unions["dropped"] = []
    reference.write_text(json.dumps(unions), encoding="utf-8")
    every_line_passes(monkeypatch)
    assert build.main(["--out", str(tmp_path / "out.rl")]) == 1
    assert shipped.read_bytes() == b"old store"
    assert "packaged" not in capsys.readouterr().out
    assert [event["problems"] for event in log_events(tmp_path)
            if (event["stage"], event["event"]) == ("package", "kept")] == [1]


def test_a_build_from_named_rows_ships_nothing(tmp_path, capsys):
    assert checked_build(tmp_path, "--expected", EXPECTED, "--unions", UNIONS) == 0
    out = capsys.readouterr().out
    assert "63 passed, 0 failed" in out and "packaged" not in out
    assert not (tmp_path / "data").exists()


def test_a_held_shipped_store_fails_the_build_and_says_what_to_stop(tmp_path, monkeypatch, capsys):
    shipped = real_layout(tmp_path)
    every_line_passes(monkeypatch)
    replace = os.replace

    def refuse_the_shipped_store(staged, target):
        if Path(target).resolve() == shipped.resolve():
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        replace(staged, target)

    monkeypatch.setattr(build.os, "replace", refuse_the_shipped_store)
    assert build.main(["--out", str(tmp_path / "out.rl")]) == 1
    captured = capsys.readouterr()
    assert "crosstalk.rl is in use by another process" in captured.err and "stop crosstalk serve first" in captured.err
    assert "packaged" not in captured.out
    assert shipped.read_bytes() == b"old store"


def test_build_refuses_to_build_onto_the_shipped_store(tmp_path, capsys):
    with pytest.raises(SystemExit):
        build.main(["--rows", str(FIXTURE_ROWS), "--out", str(Path("data") / "crosstalk.rl")])
    assert "is the shipped store" in capsys.readouterr().err
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("field", ["fold", "start_s"])
def test_a_row_with_a_non_number_is_one_build_error_and_keeps_the_old_store(tmp_path, capsys, field):
    rows_dir = tmp_path / "rows"
    shutil.copytree(FIXTURE_ROWS, rows_dir)   # a copy: the fixture itself stays as it is
    store = tmp_path / "kept.rl"
    assert build.main(["--rows", str(rows_dir), "--out", str(store)]) == 0
    before = store.read_bytes()
    path = rows_dir / "esc50.csv"
    with open(path, encoding="utf-8", newline="") as handle:
        records = list(csv.DictReader(handle))
    records[1][field] = "notanumber"   # the second data row, line 3 of the file
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CanonicalRow._fields), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    capsys.readouterr()
    assert build.main(["--rows", str(rows_dir), "--out", str(store)]) == 1
    captured = capsys.readouterr()
    lines = [line for line in captured.err.splitlines() if line.strip() and not line.startswith('{"ts"')]
    assert lines == [f"crosstalk build: {path}, line 3: {field} is 'notanumber', not a whole number"]
    assert "Traceback" not in captured.err and not captured.out
    assert store.read_bytes() == before
    invalid = [event for event in log_events(tmp_path) if event["event"] == "rows_invalid"]
    assert [(e["file"], e["line"], e["field"]) for e in invalid] == [("esc50.csv", 3, field)]
    assert "notanumber" not in json.dumps(invalid)   # the log carries where, not what the file says
