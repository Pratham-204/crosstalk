import csv
import json
import os
import shutil
from collections import Counter
from pathlib import Path

import pytest

from crosstalk import build, load_models as cli
from crosstalk.build import BuildError, build_store
from crosstalk.load_models import ModelsError, load_models
from crosstalk.store import open_store

REPO = Path(__file__).resolve().parent.parent
ROWS = REPO / "fixtures" / "tiny" / "rows"
MODELS = REPO / "fixtures" / "tiny" / "models.csv"
SPLIT_MAP = REPO / "models" / "split_map.csv"
HEADER = ["model", "paper_url", "role", "dataset", "split", "metric", "value", "quote", "quote_url", "status",
          "coverage", "exposure_type", "caveat"]
# What fixtures/tiny/models.csv maps to: line 2 gives two edges, lines 12 and 13 two each, line 5 is dropped.
EDGES = {"TRAINED_ON": 10, "REPORTS": 5, "APPLIED": 2, "CLEANED_AGAINST": 1}


@pytest.fixture(scope="module")
def bare_store(tmp_path_factory) -> Path:
    """The fixture rows as a store with no models, built once."""
    folder = tmp_path_factory.mktemp("bare")
    before = Path.cwd()
    os.chdir(folder)
    try:
        build_store(ROWS, folder / "bare.rl", "bare")
    finally:
        os.chdir(before)
    return folder / "bare.rl"


@pytest.fixture
def store(bare_store, tmp_path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return Path(shutil.copy(bare_store, tmp_path / "store.rl"))


@pytest.fixture
def loaded(store) -> Path:
    load_models(store, MODELS, SPLIT_MAP, "test")
    return store


def query(store: Path, text: str, params: dict | None = None) -> list[dict]:
    conn = open_store(store)
    try:
        return conn.execute(text, params or {}).fetchall()
    finally:
        conn.close()


def events(folder: Path, name: str) -> list[dict]:
    lines = [json.loads(line) for path in (folder / "build" / "logs").iterdir()
             for line in path.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line["stage"] == "models" and line["event"] == name]


def models_csv(tmp_path: Path, extra: list[dict], drop_lines: tuple[int, ...] = ()) -> Path:
    """A copy of the fixture table with `extra` rows appended and the given CSV lines (header is line 1) removed."""
    with MODELS.open(encoding="utf-8", newline="") as handle:
        rows = [row for line, row in enumerate(csv.DictReader(handle), start=2) if line not in drop_lines]
    path = tmp_path / "models.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows + [{**dict.fromkeys(HEADER, ""), **row} for row in extra])
    return path


TRAINED = {"model": "M1", "paper_url": "https://example.org/fixture/m1", "role": "trained_on", "dataset": "X",
           "quote": "Fixture quote.", "quote_url": "https://example.org/fixture/m1", "status": "confirmed",
           "exposure_type": "audio only"}


def test_edges_by_type(store):
    created = load_models(store, MODELS, SPLIT_MAP, "test")
    assert created == {"Model": 3, **EDGES}
    in_store = {row["type"]: row["n"] for row in query(store, "MATCH (:Model)-[e]->() RETURN type(e) AS type, count(*) AS n")}
    assert in_store == EDGES
    assert query(store, "MATCH (m:Model) RETURN count(m) AS n") == [{"n": 3}]


def test_two_edges_one_split(loaded):
    rows = query(loaded, "MATCH (:Model {name: 'M2'})-[e:TRAINED_ON]->(:Split {name: 'audioset_unbalanced'}) "
                         "RETURN e.edge_id AS edge_id, e.status AS status, e.coverage AS coverage ORDER BY edge_id")
    assert rows == [{"edge_id": 12, "status": "confirmed", "coverage": "full"},
                    {"edge_id": 13, "status": "partial", "coverage": "subset"}]


def test_row_coverage_overrides_map(loaded):
    rows = query(loaded, "MATCH (m:Model)-[e:TRAINED_ON]->(:Split {name: 'wavcaps_fs'}) "
                         "RETURN m.name AS model, e.coverage AS coverage ORDER BY model")
    assert rows == [{"model": "M1", "coverage": "subset"}, {"model": "M2", "coverage": "full"}]


def test_unmapped_table_split_keeps_its_name_with_full_coverage(loaded):
    rows = query(loaded, "MATCH (:Model {name: 'M1'})-[e:TRAINED_ON]->(s:Split {name: 'clotho_dev'}) "
                         "RETURN e.coverage AS coverage, e.status AS status")
    assert rows == [{"coverage": "full", "status": "unclear"}]


def test_unknown_split_raises(store, tmp_path):
    bad = models_csv(tmp_path, [{**TRAINED, "split": "no_such_split"}])
    with pytest.raises(ModelsError, match=r"line 21.*no_such_split"):
        load_models(store, bad, SPLIT_MAP, "test")
    assert query(store, "MATCH (m:Model) RETURN count(m) AS n") == [{"n": 0}]   # nothing is written before every row is valid
    assert events(tmp_path, "invalid")[0]["line"] == 21

    reports = models_csv(tmp_path, [{"model": "M1", "paper_url": TRAINED["paper_url"], "role": "reports",
                                     "split": "fsd50k_dev", "metric": "mAP", "value": "1.0", "quote": "q",
                                     "quote_url": "u"}])
    with pytest.raises(ModelsError, match=r"line 21.*fsd50k_dev"):   # a table split is not a benchmark split
        load_models(store, reports, SPLIT_MAP, "test")


def test_dropped_row_logged(store, tmp_path):
    load_models(store, MODELS, SPLIT_MAP, "test")
    dropped = events(tmp_path, "row_dropped")
    assert [(e["line"], e["model"], e["table_split"]) for e in dropped] == [(5, "M1", "freesound_unstated")]
    assert query(store, "MATCH ()-[e:TRAINED_ON]->() WHERE e.edge_id = 5 RETURN count(e) AS n") == [{"n": 0}]


def test_overlap_statement_on_model(loaded):
    rows = query(loaded, "MATCH (m:Model) RETURN m.name AS name, m.paper_url AS paper_url, "
                         "m.overlap_statement AS statement, m.overlap_statement_url AS url ORDER BY name")
    assert [row["name"] for row in rows] == ["M1", "M2", "M3"]
    assert rows[0]["statement"] == "No statement on overlap in the paper"
    assert rows[1]["statement"] == "Fixture statement: M2 removes the clips on one exclusion list."
    for row in rows:
        assert row["paper_url"] == row["url"] == f"https://example.org/fixture/{row['name'].lower()}"


def test_edge_id_is_csv_line(loaded):
    rows = query(loaded, "MATCH (m:Model)-[e:TRAINED_ON]->(s:Split) RETURN e.edge_id AS edge_id, s.name AS split")
    assert Counter(row["edge_id"] for row in rows) == Counter({2: 2, 3: 1, 4: 1, 10: 1, 11: 1, 12: 2, 13: 2})
    assert {row["split"] for row in rows if row["edge_id"] == 2} == {"fsd50k_train", "fsd50k_val"}


def test_edge_to_empty_split(loaded):
    rows = query(loaded, "MATCH (:Model {name: 'M2'})-[e:TRAINED_ON]->(s:Split {name: 'audioset_balanced'}) "
                         "RETURN s.size AS size, e.edge_id AS edge_id ORDER BY edge_id")
    assert rows == [{"size": 0, "edge_id": 12}, {"size": 0, "edge_id": 13}]


def test_edge_properties(loaded):
    (edge,) = query(loaded, "MATCH (:Model {name: 'M1'})-[e:TRAINED_ON]->(:Split {name: 'fsd50k_train'}) "
                            "RETURN e.status AS status, e.coverage AS coverage, e.exposure_type AS exposure_type, "
                            "e.quote AS quote, e.url AS url, e.edge_id AS edge_id")
    assert edge == {"status": "confirmed", "coverage": "full", "exposure_type": "audio and labels",
                    "quote": "Fixture quote: M1 trains on the FSD50K dev set.",
                    "url": "https://example.org/fixture/m1", "edge_id": 2}
    reports = query(loaded, "MATCH (:Model {name: 'M1'})-[e:REPORTS]->(s:Split) RETURN s.name AS split, "
                            "e.metric AS metric, e.value AS value, e.setting AS setting, e.caveat AS caveat, e.quote AS quote, "
                            "e.url AS url "
                            "ORDER BY split, metric")
    assert [(r["split"], r["metric"], r["value"], r["caveat"]) for r in reports] == [
        ("esc50", "accuracy", 90.0, "Fixture caveat: zero-shot"), ("esc50", "mAP", 55.0, None),
        ("us8k", "accuracy", 80.0, None)]
    # the setting is the table's dataset column: it tells two numbers on one benchmark apart
    assert [r["setting"] for r in reports] == ["ESC-50", "ESC-50 linear probe", "UrbanSound8K"]
    assert all(r["quote"] and r["url"] for r in reports)
    applied = query(loaded, "MATCH (m:Model)-[e:APPLIED]->(l:ExclusionList) RETURN m.name AS model, l.name AS list, "
                            "e.quote AS quote, e.url AS url ORDER BY model")
    assert [(r["model"], r["list"]) for r in applied] == [("M2", "ub8k_esc50_vggsound"), ("M3", "all_ac")]
    assert all(r["quote"] and r["url"] for r in applied)
    cleaned = query(loaded, "MATCH (m:Model)-[e:CLEANED_AGAINST]->(s:Split) RETURN m.name AS model, s.name AS split, "
                            "e.quote AS quote, e.url AS url")
    assert [(r["model"], r["split"]) for r in cleaned] == [("M3", "esc50")] and cleaned[0]["quote"] and cleaned[0]["url"]


def test_fallback_rows_apply_only_when_the_main_target_is_not_in_the_store(store, tmp_path):
    # audioset_strong_train is not a split of this store (cut 4), so its two fallback rows apply.
    table = models_csv(tmp_path, [{**TRAINED, "split": "audioset_strong_train"}])
    load_models(store, table, SPLIT_MAP, "test")
    rows = query(store, "MATCH ()-[e:TRAINED_ON]->(s:Split) WHERE e.edge_id = 21 RETURN s.name AS split, e.coverage AS coverage ORDER BY split")
    assert rows == [{"split": "audioset_balanced", "coverage": "subset"}, {"split": "audioset_unbalanced", "coverage": "subset"}]

    custom = tmp_path / "split_map.csv"
    custom.write_text(SPLIT_MAP.read_text(encoding="utf-8")
                      + "fixture_table,esc50,full,\nfixture_table,us8k,subset,yes\n", encoding="utf-8", newline="\n")
    table = models_csv(tmp_path, [{**TRAINED, "split": "fixture_table"}])
    load_models(store, table, custom, "test")
    rows = query(store, "MATCH ()-[e:TRAINED_ON]->(s:Split) WHERE e.edge_id = 21 RETURN s.name AS split, e.coverage AS coverage")
    assert rows == [{"split": "esc50", "coverage": "full"}]


def test_loading_twice_leaves_one_copy(store):
    load_models(store, MODELS, SPLIT_MAP, "test")
    assert load_models(store, MODELS, SPLIT_MAP, "test") == {"Model": 3, **EDGES}
    assert query(store, "MATCH (m:Model) RETURN count(m) AS n") == [{"n": 3}]
    assert query(store, "MATCH (:Model)-[e]->() RETURN count(e) AS n") == [{"n": sum(EDGES.values())}]


@pytest.mark.parametrize("change, message", [
    ({"status": "maybe"}, r"line 21.*status"),
    ({"exposure_type": "telepathy"}, r"line 21.*exposure_type"),
    ({"coverage": "most"}, r"line 21.*coverage"),
    ({"quote": ""}, r"line 21.*quote"),
    ({"role": "endorsed"}, r"line 21.*role"),
    ({"model": "M9"}, r"M9.*overlap_statement"),
])
def test_bad_rows_raise_and_name_the_line(store, tmp_path, change, message):
    bad = models_csv(tmp_path, [{**TRAINED, "split": "wavcaps_fs", **change}])
    with pytest.raises(ModelsError, match=message):
        load_models(store, bad, SPLIT_MAP, "test")


def test_reports_value_must_be_a_number_and_lists_must_exist(store, tmp_path):
    base = {"model": "M1", "paper_url": TRAINED["paper_url"], "quote": "q", "quote_url": "u"}
    with pytest.raises(ModelsError, match=r"line 21.*value"):
        load_models(store, models_csv(tmp_path, [{**base, "role": "reports", "split": "esc50", "metric": "acc", "value": "high"}]),
                    SPLIT_MAP, "test")
    with pytest.raises(ModelsError, match=r"line 21.*no_such_list"):
        load_models(store, models_csv(tmp_path, [{**base, "role": "applied", "split": "no_such_list", "status": "confirmed"}]),
                    SPLIT_MAP, "test")


def test_two_overlap_statements_for_one_model_raise(store, tmp_path):
    bad = models_csv(tmp_path, [{"model": "M3", "paper_url": "https://example.org/fixture/m3", "role": "overlap_statement",
                                 "quote": "A second statement.", "quote_url": "u"}])
    with pytest.raises(ModelsError, match=r"line 21.*M3.*overlap_statement"):
        load_models(store, bad, SPLIT_MAP, "test")


def test_no_personal_or_row_text_in_logs(store, tmp_path):
    load_models(store, MODELS, SPLIT_MAP, "test")
    text = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "build" / "logs").iterdir())
    assert "Fixture quote" not in text and "Fixture statement" not in text
    (done,) = events(tmp_path, "done")
    assert done["models"] == 3 and done["edges"] == EDGES and done["dropped"] == 1 and "seconds" in done


def test_cli_prints_edges_by_type(store, capsys):
    assert cli.main(["--store", str(store), "--models", str(MODELS), "--split-map", str(SPLIT_MAP)]) == 0
    out = capsys.readouterr().out
    assert "3 models" in out and "TRAINED_ON 10" in out and "REPORTS 5" in out
    assert cli.main(["--store", str(store), "--models", str(MODELS.with_name("missing.csv")), "--split-map", str(SPLIT_MAP)]) == 1


def test_build_main_loads_the_models(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out.rl"
    assert build.main(["--rows", str(ROWS), "--out", str(out), "--models", str(MODELS), "--split-map", str(SPLIT_MAP)]) == 0
    assert query(out, "MATCH (m:Model) RETURN count(m) AS n") == [{"n": 3}]
    assert "3 models" in capsys.readouterr().out


def test_build_without_a_models_file_builds_and_says_so(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out.rl"
    assert build.main(["--rows", str(ROWS), "--out", str(out)]) == 0     # no models/models.csv under the cwd
    assert query(out, "MATCH (m:Model) RETURN count(m) AS n") == [{"n": 0}]
    lines = [json.loads(line) for path in (tmp_path / "build" / "logs").iterdir() for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line for line in lines if line["event"] == "models_skipped"]


def test_bad_models_fail_the_build_and_keep_the_old_store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out.rl"
    build_store(ROWS, out, "first")
    before = out.read_bytes()
    bad = models_csv(tmp_path, [{**TRAINED, "split": "no_such_split"}])
    with pytest.raises(BuildError, match="no_such_split"):
        build_store(ROWS, out, "second", models=bad, split_map=SPLIT_MAP)
    assert out.read_bytes() == before
    assert not out.with_name("out.tmp.rl").exists()


def test_committed_fixture_store_has_the_models():
    store = REPO / "fixtures" / "tiny.rl"
    assert query(store, "MATCH (m:Model) RETURN count(m) AS n") == [{"n": 3}]
    in_store = {row["type"]: row["n"] for row in query(store, "MATCH (:Model)-[e]->() RETURN type(e) AS type, count(*) AS n")}
    assert in_store == EDGES


def test_a_batch_that_creates_fewer_edges_than_rows_is_an_error(loaded):
    # relate skips a row silently when its MATCH finds no node (measured on 1.5.0), so the loader counts.
    conn = open_store(loaded, read_only=False)
    try:
        with pytest.raises(ModelsError, match="created 0 of 1"):
            cli._create(conn, cli._CREATE_EDGES["CLEANED_AGAINST"],
                        [{"model": "M3", "target": "no_such_split", "quote": "q", "url": "u"}], "CLEANED_AGAINST edges")
    finally:
        conn.close()


@pytest.mark.parametrize("role, split", [("applied", "all_ac"), ("cleaned_against", "esc50")])
def test_a_mitigation_row_must_be_confirmed(store, tmp_path, role, split):
    bad = models_csv(tmp_path, [{"model": "M3", "paper_url": "https://example.org/fixture/m3", "role": role, "split": split,
                                 "quote": "q", "quote_url": "u", "status": "partial"}])
    with pytest.raises(ModelsError, match=r"line 21.*status.*confirmed"):
        load_models(store, bad, SPLIT_MAP, "test")
