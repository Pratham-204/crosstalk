"""Static checks on the query page (site/query.html), its vendored engine and the committed subgraph.

Nothing here starts a browser. The page itself is checked by hand in headless Chrome; the PR records that run.
"""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from crosstalk.export_subgraph import FILES, ready_made_queries
from crosstalk.store import REPO_ROOT, open_store

SITE = REPO_ROOT / "site"
VENDOR = SITE / "vendor" / "relate-wasm"
SUBGRAPH = SITE / "subgraph"
FORBIDDEN = ("same clip", "cheat", "inflat", "leak")
HOSTED = "https://pratham-204.github.io/crosstalk/query.html"
LOCAL = "http://127.0.0.1:8080/query.html"
LOADED = ("relate.js", "relate_bg.wasm", "snippets/relate-wasm-790feba5c64d2149/js/opfs.js")


def read(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def version_note() -> dict:
    """VERSION as a dict: `key: value` lines, and one `sha256 <hex> <path>` line per vendored file."""
    note, hashes = {}, {}
    for line in (VENDOR / "VERSION").read_text(encoding="utf-8").splitlines():
        if line.startswith("sha256 "):
            _, digest, path = line.split()
            hashes[path] = digest
        elif ": " in line and not line.startswith(" "):
            key, value = line.split(": ", 1)
            note[key] = value
    note["sha256"] = hashes
    return note


def test_every_file_the_page_links_exists():
    html = read("query.html")
    linked = re.findall(r'(?:src|href)="([^"#][^"]*)"', html)
    local = [target for target in linked if not target.startswith(("http://", "https://"))]
    assert sorted(local) == ["explore.js", "index.html", "query.css", "query.js", "style.css"]
    for target in local:
        assert (SITE / target).is_file(), target
    # The explorer asks for one more file, its statements, by a path beside the page.
    assert set(re.findall(r'fetch\("([^"]+)"\)', read("explore.js"))) == {"explore.json"}
    assert (SITE / "explore.json").is_file()
    script = read("query.js")
    paths = set(re.findall(r'"((?:vendor|subgraph)/[^"]+)"', script))
    assert paths == {"vendor/relate-wasm/relate.js"} | {f"subgraph/{name}" for name in FILES}
    for path in paths:
        assert (SITE / path).is_file(), path


def test_the_vendor_folder_holds_only_what_the_page_loads_and_the_licence():
    files = sorted(path.relative_to(VENDOR).as_posix() for path in VENDOR.rglob("*") if path.is_file())
    assert files == sorted(LOADED + ("LICENSE", "THIRDPARTY-NOTICES.md", "VERSION"))
    glue = (VENDOR / "relate.js").read_text(encoding="utf-8")
    imported = re.findall(r"from '(\./[^']+)'", glue)
    assert imported == ["./snippets/relate-wasm-790feba5c64d2149/js/opfs.js"]
    assert "new URL('relate_bg.wasm', import.meta.url)" in glue
    assert "Apache License" in (VENDOR / "LICENSE").read_text(encoding="utf-8")


def test_the_vendored_bytes_are_the_pinned_ones():
    note = version_note()
    assert note["package"] == "@relate/relate-wasm" and note["version"] == "1.6.0"
    assert re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", note["integrity"])
    assert sorted(note["sha256"]) == sorted(LOADED)
    for path, digest in note["sha256"].items():
        assert sha256(VENDOR / path) == digest, path


def test_the_page_names_the_versions_it_runs():
    html, script = read("query.html"), read("query.js")
    assert "relate-wasm 1.6.0" in html and "Relate 1.5.0" in html
    assert f'RELATE_WASM = "{version_note()["version"]}"' in script


def test_no_external_url():
    html = read("query.html")
    assert {url.rstrip(".,") for url in re.findall(r"https?://[^\s\"'<>]+", html)} == {HOSTED, LOCAL}
    assert not re.search(r'<(?:script|link|img|iframe)[^>]+(?:src|href)="(?:https?:)?//', html)
    for name in ("query.js", "query.css", "explore.js", "explore.json"):
        text = read(name)
        assert "http://" not in text and "https://" not in text and "url(" not in text, name
    for name in ("query.js", "explore.js"):
        script = read(name)
        for call in ("XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "document.cookie", "localStorage"):
            assert call not in script, (name, call)
    # The vendored glue asks for one thing, the .wasm file beside it.
    assert (VENDOR / "relate.js").read_text(encoding="utf-8").count("fetch(") == 1


def test_wording():
    for path in [SITE / "query.html", SITE / "query.js", SITE / "query.css", SITE / "explore.js", SITE / "explore.json",
                 *(SUBGRAPH / name for name in FILES)]:
        text = path.read_text(encoding="utf-8").lower()
        for word in FORBIDDEN:
            assert word not in text, (path.name, word)
    assert "exposure, not effect" in read("query.html")


def test_from_disk_the_page_says_where_to_go():
    html, script = read("query.html"), read("query.js")
    (sentence,) = re.findall(r'<p id="from-disk"[^>]*hidden[^>]*>(.*?)</p>', html, re.S)
    assert HOSTED in sentence and LOCAL in sentence and "python -m http.server 8080" in sentence
    assert 'location.protocol === "file:"' in script
    # The box is hidden until the engine holds the graph, so a failed load never shows a dead box.
    assert re.search(r'<div id="query-ui"[^>]*hidden', html)
    assert "<noscript>" in html


def test_the_page_states_what_the_data_is():
    html = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", read("query.html")))
    manifest = json.loads((SUBGRAPH / "manifest.json").read_text(encoding="utf-8"))
    assert f"{manifest['node_count']:,} nodes" in html and f"{manifest['relationship_count']:,} relationships" in html
    for words in ("proof subgraph", "not the full store", "no Clotho clip", "no uploader", "all 18 splits",
                  f"all {manifest['nodes']['Model']} models", "true only on this subgraph"):
        assert words in html, words


def test_the_committed_subgraph_is_within_budget_and_names_the_shipped_store():
    assert sorted(path.name for path in SUBGRAPH.iterdir()) == sorted(FILES)
    assert sum((SUBGRAPH / name).stat().st_size for name in FILES) < 5_000_000
    manifest = json.loads((SUBGRAPH / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["store"] == {"file": "crosstalk.rl", "sha256": sha256(REPO_ROOT / "data" / "crosstalk.rl")}
    assert json.loads((SUBGRAPH / "queries.json").read_text(encoding="utf-8")) == ready_made_queries()
    nodes = json.loads((SUBGRAPH / "nodes.json").read_text(encoding="utf-8"))
    assert set(nodes) == {"Split", "Model", "ExclusionList", "Recording", "Video", "Clip"}
    clips = nodes["Clip"]
    datasets = {row[clips["columns"].index("dataset")] for row in clips["rows"]}
    assert "clotho" not in datasets and datasets == {"esc50", "us8k", "fsd50k", "wavcaps_fs", "audiocaps", "audioset"}


def test_every_element_query_js_looks_up_exists():
    html, script = read("query.html"), read("query.js")
    ids = set(re.findall(r'getElementById\("([^"]+)"\)', script))
    assert len(ids) >= 6 and all(f'id="{name}"' in html for name in ids), ids
    assert ".innerHTML" not in script and "document.write" not in script and "eval(" not in script


def test_the_page_only_reads_and_caps_the_table():
    script = read("query.js")
    assert "readOnly: true" in script and "ROW_CAP = 200" in script
    assert "setStatementTimeout(" in script
    assert "ctrlKey" in script and "metaKey" in script


def test_query_js_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run([node, "--check", str(SITE / "query.js")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_every_element_explore_js_looks_up_exists():
    html, script = read("query.html"), read("explore.js")
    ids = set(re.findall(r'getElementById\("([^"]+)"\)', script))
    assert len(ids) >= 10 and all(f'id="{name}"' in html for name in ids), ids
    assert ".innerHTML" not in script and "document.write" not in script and "eval(" not in script


def test_explore_js_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run([node, "--check", str(SITE / "explore.js")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_explorer_never_touches_the_database_and_its_reads_are_read_only():
    assert "execute(" not in read("explore.js")
    (body,) = re.findall(r"\n  function read\(statement, params\) \{\n(.*?)\n  \}\n", read("query.js"), re.S)
    assert "db.execute(" in body and "readOnly: true" in body


def test_the_page_loads_explore_js_before_query_js():
    # The explorer's listener must exist before query.js can say the page is ready.
    assert re.findall(r'<script src="([^"]+)"></script>', read("query.html")) == ["explore.js", "query.js"]


def test_the_explorer_path_statement_is_the_proof_path_query():
    source = (REPO_ROOT / "queries" / "03-proof-path.cypher").read_text(encoding="utf-8")
    kept = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("//"))
    expected = " ".join(kept.split())
    assert expected.endswith(";")
    statements = json.loads(read("explore.json"))
    assert sorted(statements) == ["clips", "pairs", "path"]
    assert " ".join(statements["path"].split()) == expected[:-1].rstrip()
    assert "$uid" in statements["path"]


def by_shape(rows: list, start: int) -> dict:
    """Rows grouped by which of their columns hold a value, as query.js groups them before it loads them."""
    shapes: dict = {}
    for row in rows:
        shapes.setdefault(tuple(at for at in range(start, len(row)) if row[at] is not None), []).append(row)
    return shapes


@pytest.fixture(scope="module")
def subgraph_store(tmp_path_factory):
    """site/subgraph loaded into a Relate store with the statements query.js uses to load it into the page."""
    nodes = json.loads((SUBGRAPH / "nodes.json").read_text(encoding="utf-8"))
    relationships = json.loads((SUBGRAPH / "relationships.json").read_text(encoding="utf-8"))
    conn = open_store(tmp_path_factory.mktemp("subgraph") / "subgraph.rl", read_only=False)
    try:
        for label, table in nodes.items():
            conn.execute(f"CREATE INDEX FOR (n:{label}) ON (n.{table['key']})", {}).consume()
            for present, rows in by_shape(table["rows"], 0).items():
                props = ", ".join(f"{table['columns'][at]}: r[{at}]" for at in present)
                conn.execute(f"UNWIND $rows AS r CREATE (:{label} {{{props}}})", {"rows": rows}).consume()
        for kind, table in relationships.items():
            start = f"(a:{table['from']} {{{nodes[table['from']]['key']}: r[0]}})"
            end = f"(b:{table['to']} {{{nodes[table['to']]['key']}: r[1]}})"
            for present, rows in by_shape(table["rows"], 2).items():
                props = ", ".join(f"{table['columns'][at - 2]}: r[{at}]" for at in present)
                conn.execute(f"UNWIND $rows AS r MATCH {start} MATCH {end} CREATE (a)-[:{kind}" +
                             (f" {{{props}}}" if props else "") + "]->(b)", {"rows": rows}).consume()
        yield conn
    finally:
        conn.close()


def test_the_explorer_pair_counts_equal_the_full_store(subgraph_store):
    manifest = json.loads((SUBGRAPH / "manifest.json").read_text(encoding="utf-8"))
    held = (subgraph_store.execute("MATCH (n) RETURN count(n) AS n", {}).fetchall()[0]["n"],
            subgraph_store.execute("MATCH ()-[r]->() RETURN count(r) AS n", {}).fetchall()[0]["n"])
    assert held == (manifest["node_count"], manifest["relationship_count"])
    pairs = json.loads(read("explore.json"))["pairs"]

    def counts(conn) -> dict:
        return {(row["benchmark"], row["training"]): row["affected"] for row in conn.execute(pairs, {}).fetchall()}

    on_the_page = counts(subgraph_store)
    full = open_store(REPO_ROOT / "data" / "crosstalk.rl")
    try:
        in_the_store = counts(full)
    finally:
        full.close()
    assert on_the_page[("esc50", "fsd50k_train")] == 399
    assert {benchmark for benchmark, _ in on_the_page} <= set(manifest["benchmark_splits"])
    assert {training for _, training in on_the_page} <= set(manifest["training_splits"])
    assert {pair: in_the_store.get(pair) for pair in on_the_page} == on_the_page
    # The page says so only because the line above holds.
    assert "For these pairs the counts equal the full store's." in re.sub(r"\s+", " ", read("query.html"))


def test_the_main_page_stays_static_and_links_the_query_page():
    html = read("index.html")
    for call in ("fetch(", "XMLHttpRequest", "import("):
        assert call not in html, call
    assert html.count('href="query.html"') == 1
    explore = html[html.index('<section id="explore"'):html.index('<section id="rebuild"')]
    assert 'href="query.html"' in explore
    assert sorted(re.findall(r'<(?:script|link)[^>]+(?:src|href)="([^"]+)"', html)) == ["app.js", "data.js", "style.css"]
