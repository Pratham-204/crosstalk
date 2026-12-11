"""Export a proof subgraph for the query page: site/subgraph/, loaded by site/query.html into Relate's WebAssembly build.

    python -m crosstalk.export_subgraph --store data/crosstalk.rl --out site/subgraph

The page cannot hold the full store, so it gets the part that proves the lead figures:

- every ESC-50 and UrbanSound8K clip that shares a recording with a Freesound training split, the recordings, and
  the training-side clips cut from them;
- every AudioCaps test clip that shares a video with an AudioSet training split, the videos, and the AudioSet
  clips on them;
- all 18 Split nodes, every Model, every ExclusionList (as the target of APPLIED; none of its LISTS edges), and the
  TRAINED_ON, REPORTS, APPLIED and CLEANED_AGAINST edges with their properties.

It holds no Uploader node and no uploader key. It holds no Clotho clip: Clotho clip ids are file names written by
uploaders, and this project lists them in nothing it publishes. The three Clotho Split nodes stay, so a paper's
training claim on Clotho is still an edge.

Four files, all read from the store read-only through crosstalk.store. Rows are sorted, the store is named by file
name and SHA-256 only, and nothing carries a timestamp, so two exports of one store are identical bytes:

- manifest.json       what the subgraph holds, its counts and the store it came from
- nodes.json          per label: the key property, the columns, and one row per node
- relationships.json  per type: the two end labels, the property columns, and one row per relationship
                      (start key, end key, then the properties)
- queries.json        the ready-made queries: statements of the repository's query files with their parameters
                      filled in, each with the file it comes from and whether its answer equals the full store's
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

from crosstalk.log import log_event, new_run_id
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT, _statements, open_store

QUERIES = REPO_ROOT / "queries"
FILES = ("manifest.json", "nodes.json", "relationships.json", "queries.json")
WORKED_UID = "esc50:1-101336-A-30.wav"
NODE_KEYS = {"Split": "name", "Model": "name", "ExclusionList": "name", "Recording": "fsid", "Video": "ytid",
             "Clip": "uid"}
MODEL_EDGES = {"TRAINED_ON": "Split", "REPORTS": "Split", "APPLIED": "ExclusionList", "CLEANED_AGAINST": "Split"}
SCOPES = ("equals the full store", "part of the full store's rows", "true only on this subgraph")


class Family(NamedTuple):
    """One source family of the subgraph: benchmark clips, the sources they share with training clips, those clips."""
    benchmarks: tuple[str, ...]
    training: tuple[str, ...]
    edge: str          # the clip-to-source relationship
    source: str        # the source's label


def _training(family: str, datasets: set[str] | None = None) -> tuple[str, ...]:
    """The family's training splits, by role in the split table. Never a Clotho split."""
    return tuple(name for name, info in SPLITS.items()
                 if info.family == family and info.role == "training" and info.dataset != "clotho"
                 and (datasets is None or info.dataset in datasets))


FAMILIES = (
    Family(("esc50", "us8k"), _training("freesound"), "CUT_FROM", "Recording"),
    Family(("audiocaps_test",), _training("youtube", {"audioset"}), "FROM_VIDEO", "Video"),
)

# The benchmark clip, the source it shares, and the training-side clip, one row per path. Joins only.
SHARED = """MATCH (se:Split)<-[:IN_SPLIT]-(e:Clip)-[:{edge}]->(src:{source})<-[:{edge}]-(t:Clip)-[:IN_SPLIT]->(st:Split)
WHERE se.name IN $benchmarks AND st.name IN $training
RETURN properties(e) AS eval_clip, se.name AS eval_split, src.{key} AS source, properties(t) AS train_clip,
       st.name AS train_split"""


class SubgraphError(RuntimeError):
    """The store cannot give the subgraph the page promises. The message says what is missing."""


def _statement(file: str, index: int) -> str:
    """Statement `index` (counted from 1) of a query file, without its comment lines and its closing semicolon."""
    chunk = _statements((QUERIES / file).read_text(encoding="utf-8"))[index - 1]
    return "\n".join(line for line in chunk.splitlines() if not line.lstrip().startswith("//")).strip()


def _fill(statement: str, **params: str) -> str:
    """`statement` with each $name replaced by a Cypher literal. Raises when a parameter is not in the statement."""
    for name, literal in params.items():
        statement, count = re.subn(r"\$" + name + r"\b", lambda _: literal, statement)
        if count == 0:
            raise SubgraphError(f"the statement has no ${name} parameter to fill in")
    return statement


def _swap(statement: str, old: str, new: str) -> str:
    """`statement` with one line changed. Raises when the query file no longer has that line."""
    if statement.count(old) != 1:
        raise SubgraphError(f"expected one {old!r} in the statement, found {statement.count(old)}")
    return statement.replace(old, new)


def ready_made_queries() -> list[dict]:
    """The page's ready-made queries, in page order. Each is a statement this repository already ships."""
    model_filter = "WHERE $model IS NULL OR m.name = $model"
    ci_file = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    headline = ("MATCH (:Split {name: 'fsd50k_train'})<-[:IN_SPLIT]-(:Clip)-[:CUT_FROM]->(:Recording)"
                "<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(:Split {name: 'esc50'}) RETURN count(DISTINCT e) AS affected")
    if headline not in ci_file.read_text(encoding="utf-8"):
        raise SubgraphError("the headline statement is no longer the one .github/workflows/ci.yml runs")
    entries = [
        ("esc50-in-fsd50k-train", "ESC-50 clips that share a recording with FSD50K train",
         ".github/workflows/ci.yml, the statement CI runs on the newest Relate release", SCOPES[0],
         "399 of ESC-50's 2,000 clips on the full store. This is exposure, not effect.", headline),
        ("worked-path", "One worked path: the clip " + WORKED_UID,
         "queries/03-proof-path.cypher, uid = '" + WORKED_UID + "'", SCOPES[0],
         "One row per training-side clip on the same recording and per paper that says it trained on that split.",
         _fill(_statement("03-proof-path.cypher", 1), uid="'" + WORKED_UID + "'")),
        ("esc50-reported-numbers", "The numbers papers report on ESC-50",
         "queries/06-model-exposure.cypher, statement 4, narrowed to ESC-50", SCOPES[0],
         "Each number is the paper's own, with the paper's label on it when it has one.",
         _swap(_statement("06-model-exposure.cypher", 4), model_filter, "WHERE b.name = 'esc50'")),
        ("splits", "The 18 splits and their sizes",
         "queries/checks/split-sizes.cypher", SCOPES[0],
         "A size counts the split's rows in its source files, not the clips this page holds.",
         _statement("checks/split-sizes.cypher", 1)),
        ("freesound-matrix", "Freesound overlap matrix",
         "queries/01-matrix-freesound.cypher", SCOPES[1],
         "Four cells: ESC-50 and UrbanSound8K against FSD50K train and WavCaps Freesound. Each equals the full "
         "store's cell. The full store has more rows, for splits this page does not hold.",
         _statement("01-matrix-freesound.cypher", 1)),
        ("audit-esc50", "Audit manifest: ESC-50 against FSD50K train",
         "queries/07-audit-manifest.cypher, eval = 'esc50', train = ['fsd50k_train'], clip_ids = null", SCOPES[0],
         "One row per affected clip and the recording it shares. The table shows the first 200 rows.",
         _fill(_statement("07-audit-manifest.cypher", 1), eval="'esc50'", train="['fsd50k_train']",
               clip_ids="null")),
        ("youtube-matrix-video", "YouTube overlap matrix, same video",
         "queries/02-matrix-youtube.cypher, statement 1", SCOPES[1],
         "One cell: AudioCaps test against AudioSet unbalanced train, 975 of 975. AudioCaps is cut from that set, "
         "so the cell holds by construction. The full store has more rows.",
         _statement("02-matrix-youtube.cypher", 1)),
        ("removed-overlaps", "Papers that say they removed overlaps",
         "queries/06-model-exposure.cypher, statement 3, for every model", SCOPES[0],
         "target is an exclusion list for APPLIED and a benchmark split for CLEANED_AGAINST.",
         _swap(_statement("06-model-exposure.cypher", 3), model_filter + "\n", "")),
    ]
    queries = []
    for ident, title, source, scope, note, statement in entries:
        queries.append({"id": ident, "title": title, "source": source, "note": note, "scope": scope,
                        "cypher": f"// {source}\n{statement}"})
    return queries


def _rows(conn, statement: str, params: dict | None = None) -> list[dict]:
    return conn.execute(statement, params or {}).fetchall()


def _table(key: str, nodes: list[dict]) -> dict:
    """One label's nodes as columns and sorted rows. The key leads; a property a node lacks is null."""
    columns = [key] + sorted({name for node in nodes for name in node} - {key})
    rows = sorted(([node.get(column) for column in columns] for node in nodes), key=_row_order)
    return {"key": key, "columns": columns, "rows": rows}


def _row_order(row: list) -> str:
    return json.dumps(row, ensure_ascii=False)


def collect(store: Path, run_id: str) -> tuple[dict, dict]:
    """The subgraph's nodes and relationships, read from `store` read-only."""
    conn = open_store(store)
    try:
        nodes = {label: {} for label in NODE_KEYS}                       # label -> key -> properties
        edges = {"IN_SPLIT": set(), "CUT_FROM": set(), "FROM_VIDEO": set()}   # (clip uid, end key)
        for label in ("Split", "Model", "ExclusionList"):
            for row in _rows(conn, f"MATCH (n:{label}) RETURN properties(n) AS p"):
                nodes[label][row["p"]["name"]] = row["p"]
        for family in FAMILIES:
            key = NODE_KEYS[family.source]
            statement = SHARED.format(edge=family.edge, source=family.source, key=key)
            paths = _rows(conn, statement, {"benchmarks": list(family.benchmarks), "training": list(family.training)})
            log_event(run_id, "export_subgraph", "family_read", source=family.source, paths=len(paths),
                      benchmarks=list(family.benchmarks), training=list(family.training))
            for path in paths:
                nodes[family.source][path["source"]] = {key: path["source"]}
                for clip, split in ((path["eval_clip"], path["eval_split"]), (path["train_clip"], path["train_split"])):
                    nodes["Clip"][clip["uid"]] = clip
                    edges["IN_SPLIT"].add((clip["uid"], split))
                    edges[family.edge].add((clip["uid"], path["source"]))
        relationships = {
            "IN_SPLIT": {"from": "Clip", "to": "Split", "columns": [], "rows": sorted(map(list, edges["IN_SPLIT"]), key=_row_order)},
            "CUT_FROM": {"from": "Clip", "to": "Recording", "columns": [], "rows": sorted(map(list, edges["CUT_FROM"]), key=_row_order)},
            "FROM_VIDEO": {"from": "Clip", "to": "Video", "columns": [], "rows": sorted(map(list, edges["FROM_VIDEO"]), key=_row_order)},
        }
        for kind, target in MODEL_EDGES.items():
            found = _rows(conn, f"MATCH (m:Model)-[x:{kind}]->(t:{target}) "
                                "RETURN m.name AS model, t.name AS target, properties(x) AS p")
            columns = sorted({name for edge in found for name in edge["p"]})
            rows = [[edge["model"], edge["target"]] + [edge["p"].get(column) for column in columns] for edge in found]
            relationships[kind] = {"from": "Model", "to": target, "columns": columns, "rows": sorted(rows, key=_row_order)}
    finally:
        conn.close()
    _refuse_what_the_page_must_not_hold(nodes)
    tables = {label: _table(NODE_KEYS[label], list(found.values())) for label, found in nodes.items()}
    return tables, relationships


def _refuse_what_the_page_must_not_hold(nodes: dict) -> None:
    """Stop before writing when a Clotho clip or an uploader key reached the subgraph."""
    for clip in nodes["Clip"].values():
        if clip.get("dataset") == "clotho" or str(clip.get("split", "")).startswith("clotho"):
            raise SubgraphError("a Clotho clip reached the subgraph; Clotho clip ids are not published")
        if any("uploader" in name.lower() for name in clip):
            raise SubgraphError("a clip carries an uploader property; uploader keys are not published here")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _dump(value: object) -> bytes:
    """Stable JSON: one row per line where the value is a table, LF line ends, a closing newline."""
    return (json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _dump_tables(tables: dict) -> bytes:
    """Tables with one row per line, so the files stay small and a diff shows the rows that changed."""
    lines = ["{"]
    names = list(tables)
    for at, name in enumerate(names):
        table = tables[name]
        head = {field: value for field, value in table.items() if field != "rows"}
        lines.append(f" {json.dumps(name)}: {{")
        for field, value in head.items():
            lines.append(f"  {json.dumps(field)}: {json.dumps(value, ensure_ascii=False)},")
        lines.append('  "rows": [')
        rows = table["rows"]
        for row_at, row in enumerate(rows):
            comma = "," if row_at < len(rows) - 1 else ""
            lines.append("   " + json.dumps(row, ensure_ascii=False, separators=(",", ":")) + comma)
        lines.append("  ]")
        lines.append(" }" + ("," if at < len(names) - 1 else ""))
    lines.append("}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def export_subgraph(store: Path, out: Path, run_id: str | None = None) -> dict:
    """Write the four files into `out` and return the manifest."""
    store, out = Path(store), Path(out)
    run_id = run_id or new_run_id()
    log_event(run_id, "export_subgraph", "start", store=store.name, out=out.name)
    tables, relationships = collect(store, run_id)
    queries = ready_made_queries()
    manifest = {
        "generated_by": "crosstalk/export_subgraph.py",
        "store": {"file": store.name, "sha256": _sha256(store)},
        "benchmark_splits": sorted(name for family in FAMILIES for name in family.benchmarks),
        "training_splits": sorted(name for family in FAMILIES for name in family.training),
        "nodes": {label: len(table["rows"]) for label, table in tables.items()},
        "relationships": {kind: len(table["rows"]) for kind, table in relationships.items()},
        "node_count": sum(len(table["rows"]) for table in tables.values()),
        "relationship_count": sum(len(table["rows"]) for table in relationships.values()),
        "ready_made_queries": len(queries),
    }
    out.mkdir(parents=True, exist_ok=True)
    written = {"manifest.json": _dump(manifest), "nodes.json": _dump_tables(tables),
               "relationships.json": _dump_tables(relationships), "queries.json": _dump(queries)}
    for name in FILES:
        (out / name).write_bytes(written[name])
    log_event(run_id, "export_subgraph", "written", out=out.name, nodes=manifest["node_count"],
              relationships=manifest["relationship_count"], bytes=sum(len(data) for data in written.values()),
              queries=len(queries))
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m crosstalk.export_subgraph", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--store", type=Path, default=REPO_ROOT / "data" / "crosstalk.rl", help="the store to read")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "site" / "subgraph", help="the folder to write")
    args = parser.parse_args(argv)
    if not args.store.exists():
        print(f"No store at {args.store}.", file=sys.stderr)
        return 2
    try:
        manifest = export_subgraph(args.store, args.out)
    except SubgraphError as error:
        print(f"Nothing written: {error}", file=sys.stderr)
        return 1
    size = sum((args.out / name).stat().st_size for name in FILES)
    print(f"Wrote {args.out}: {manifest['node_count']} nodes, {manifest['relationship_count']} relationships, "
          f"{manifest['ready_made_queries']} ready-made queries, {size} bytes in {len(FILES)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
