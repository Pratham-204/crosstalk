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
