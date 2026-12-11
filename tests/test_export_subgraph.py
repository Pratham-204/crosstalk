"""The proof subgraph the query page loads: crosstalk/export_subgraph.py on the fixture store."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from crosstalk.export_subgraph import FILES, SCOPES, export_subgraph
from crosstalk.store import REPO_ROOT, open_store

FIXTURE = REPO_ROOT / "fixtures" / "tiny.rl"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("subgraph")
    export_subgraph(FIXTURE, folder)
    return folder


def load(folder: Path, name: str) -> dict:
    return json.loads((folder / name).read_text(encoding="utf-8"))


def keys(nodes: dict, label: str) -> set:
    table = nodes[label]
    at = table["columns"].index(table["key"])
    return {row[at] for row in table["rows"]}


def test_the_files_exist(out):
    assert sorted(path.name for path in out.iterdir()) == sorted(FILES)
    for name in FILES:
        assert (out / name).stat().st_size > 0, name


def test_two_runs_give_identical_bytes(out, tmp_path):
    export_subgraph(FIXTURE, tmp_path / "again")
    for name in FILES:
        assert (tmp_path / "again" / name).read_bytes() == (out / name).read_bytes(), name


def test_files_use_lf_and_end_with_a_newline(out):
    for name in FILES:
        data = (out / name).read_bytes()
        assert b"\r" not in data and data.endswith(b"\n"), name


def test_the_fixture_subgraph_is_the_clips_that_share_a_source_with_a_training_split(out):
    nodes = load(out, "nodes.json")
    assert keys(nodes, "Clip") == {
        "esc50:1-1001-A-0.wav", "esc50:2-1001-B-0.wav", "esc50:3-1003-A-5.wav",   # benchmark side, Freesound
        "fsd50k_train:1001", "wavcaps_fs:1001", "wavcaps_fs:1003",                # training side, Freesound
        "audiocaps_test:fixtureVidC_0", "audioset_unbalanced:fixtureVidC_0",      # YouTube
    }
    assert keys(nodes, "Recording") == {1001, 1003}
    assert keys(nodes, "Video") == {"fixtureVidC"}
    # us8k:1002-3-0-0 shares its recording with fsd50k_val only, a validation split, so it stays out.
    assert not any(uid.startswith("us8k:") for uid in keys(nodes, "Clip"))


def test_every_split_model_and_list_is_there_with_its_properties(out):
    nodes = load(out, "nodes.json")
    conn = open_store(FIXTURE)
    try:
        for label in ("Split", "Model", "ExclusionList"):
            stored = [row["p"] for row in conn.execute(f"MATCH (n:{label}) RETURN properties(n) AS p", {}).fetchall()]
            table = nodes[label]
            exported = [dict(zip(table["columns"], row)) for row in table["rows"]]
            exported = [{k: v for k, v in row.items() if v is not None} for row in exported]
            assert sorted(exported, key=lambda p: p["name"]) == sorted(stored, key=lambda p: p["name"]), label
    finally:
        conn.close()
    assert len(nodes["Split"]["rows"]) == 18


def test_model_edges_keep_their_properties(out):
    relationships = load(out, "relationships.json")
    conn = open_store(FIXTURE)
    try:
        for kind in ("TRAINED_ON", "REPORTS", "APPLIED", "CLEANED_AGAINST"):
            stored = conn.execute(f"MATCH (m:Model)-[x:{kind}]->(t) RETURN m.name AS a, t.name AS b, properties(x) AS p",
                                  {}).fetchall()
            table = relationships[kind]
            exported = []
            for row in table["rows"]:
                props = {k: v for k, v in zip(table["columns"], row[2:]) if v is not None}
                exported.append({"a": row[0], "b": row[1], "p": props})
            order = lambda edge: json.dumps(edge, sort_keys=True)
            assert sorted(exported, key=order) == sorted(stored, key=order), kind
            assert stored, kind
    finally:
        conn.close()


def test_both_ends_of_every_relationship_exist(out):
    nodes, relationships = load(out, "nodes.json"), load(out, "relationships.json")
    assert set(relationships) == {"IN_SPLIT", "CUT_FROM", "FROM_VIDEO", "TRAINED_ON", "REPORTS", "APPLIED",
                                  "CLEANED_AGAINST"}
    for kind, table in relationships.items():
        assert table["rows"], kind
        starts, ends = keys(nodes, table["from"]), keys(nodes, table["to"])
        for row in table["rows"]:
            assert row[0] in starts and row[1] in ends, (kind, row[:2])


def test_every_clip_has_its_split_and_its_source(out):
    nodes, relationships = load(out, "nodes.json"), load(out, "relationships.json")
    in_split = [row[0] for row in relationships["IN_SPLIT"]["rows"]]
    sourced = [row[0] for kind in ("CUT_FROM", "FROM_VIDEO") for row in relationships[kind]["rows"]]
    assert sorted(in_split) == sorted(keys(nodes, "Clip")) == sorted(sourced)
    used = {row[1] for row in relationships["CUT_FROM"]["rows"]}
    assert used == keys(nodes, "Recording")  # no recording without a clip


def test_no_uploader_and_no_uploader_key(out):
    conn = open_store(FIXTURE)
    try:
        uploader_keys = [row["k"] for row in conn.execute("MATCH (u:Uploader) RETURN u.key AS k", {}).fetchall()]
    finally:
        conn.close()
    assert uploader_keys  # the fixture has uploaders, so their absence below means something
    for name in FILES:
        text = (out / name).read_text(encoding="utf-8")
        assert "uploader" not in text.lower() and "UPLOADED_BY" not in text, name
        for key in uploader_keys:
            assert key not in text, name
    assert "Uploader" not in load(out, "nodes.json")


def test_no_clotho_clip(out):
    conn = open_store(FIXTURE)
    try:
        clotho = [row["u"] for row in conn.execute("MATCH (c:Clip) WHERE c.dataset = 'clotho' RETURN c.uid AS u", {}).fetchall()]
    finally:
        conn.close()
    assert clotho  # the fixture has Clotho clips
    nodes = load(out, "nodes.json")
    table = nodes["Clip"]
    for row in table["rows"]:
        clip = dict(zip(table["columns"], row))
        assert clip["dataset"] != "clotho" and not clip["split"].startswith("clotho"), clip["uid"]
    for name in FILES:
        text = (out / name).read_text(encoding="utf-8")
        for uid in clotho:
            assert uid not in text and uid.split(":", 1)[1] not in text, name
    # The three Clotho splits are still nodes, so a model's training claim on them is not lost.
    assert {"clotho_dev", "clotho_val", "clotho_eval"} <= keys(nodes, "Split")


def test_rows_are_sorted(out):
    for name in ("nodes.json", "relationships.json"):
        for kind, table in load(out, name).items():
            order = [json.dumps(row, ensure_ascii=False) for row in table["rows"]]
            assert order == sorted(order), (name, kind)


def test_manifest_counts_match_the_files(out):
    manifest, nodes, relationships = (load(out, name) for name in ("manifest.json", "nodes.json", "relationships.json"))
    assert manifest["nodes"] == {label: len(table["rows"]) for label, table in nodes.items()}
    assert manifest["relationships"] == {kind: len(table["rows"]) for kind, table in relationships.items()}
    assert manifest["node_count"] == sum(manifest["nodes"].values()) == 36
    assert manifest["relationship_count"] == sum(manifest["relationships"].values()) == 34
    assert manifest["store"]["file"] == "tiny.rl" and len(manifest["store"]["sha256"]) == 64
    assert manifest["benchmark_splits"] == ["audiocaps_test", "esc50", "us8k"]
    assert manifest["training_splits"] == ["audioset_balanced", "audioset_unbalanced", "fsd50k_train", "wavcaps_fs"]
    assert str(REPO_ROOT) not in json.dumps(manifest) and "\\" not in manifest["store"]["file"]


def test_ready_made_queries_come_from_the_query_files(out):
    queries = load(out, "queries.json")
    assert len(queries) >= 4 and len({query["id"] for query in queries}) == len(queries)
    for query in queries:
        assert set(query) == {"id", "title", "source", "note", "scope", "cypher"}, query["id"]
        assert query["scope"] in SCOPES, query["id"]
        assert "$" not in query["cypher"], query["id"]  # every parameter is filled in
        assert "clotho" not in query["cypher"].lower(), query["id"]
        assert (REPO_ROOT / query["source"].split(",")[0]).is_file(), query["source"]
        for banned in ("EXISTS", "COUNT {", "COLLECT {", "CALL {"):
            assert banned not in query["cypher"], (query["id"], banned)
    by_id = {query["id"]: query for query in queries}
    assert "esc50:1-101336-A-30.wav" in by_id["worked-path"]["cypher"]
    assert "'fsd50k_train'" in by_id["esc50-in-fsd50k-train"]["cypher"]
    assert {"esc50-reported-numbers", "splits"} <= set(by_id)


def test_a_ready_made_query_is_its_file_with_the_parameters_filled_in(out):
    by_id = {query["id"]: query for query in load(out, "queries.json")}
    source = (REPO_ROOT / "queries" / "03-proof-path.cypher").read_text(encoding="utf-8")
    body = "\n".join(line for line in source.splitlines() if not line.startswith("//")).strip().rstrip(";")
    assert by_id["worked-path"]["cypher"].endswith(body.replace("$uid", "'esc50:1-101336-A-30.wav'"))


def test_ready_made_queries_run_on_the_fixture_store(out):
    conn = open_store(FIXTURE)
    try:
        for query in load(out, "queries.json"):
            conn.execute(query["cypher"], {}).fetchall()   # raises on a statement relate cannot run
    finally:
        conn.close()


def test_command_line_writes_the_same_files(out, tmp_path):
    env = {**os.environ, "DO_NOT_TRACK": "1", "RELATE_TELEMETRY": "0", "PYTHONPATH": str(REPO_ROOT)}
    result = subprocess.run([sys.executable, "-m", "crosstalk.export_subgraph", "--store", str(FIXTURE),
                             "--out", str(tmp_path / "cli")], capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr
    for name in FILES:
        assert (tmp_path / "cli" / name).read_bytes() == (out / name).read_bytes(), name
    assert "36 nodes" in result.stdout and "34 relationships" in result.stdout
