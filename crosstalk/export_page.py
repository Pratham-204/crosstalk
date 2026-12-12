"""Export the store's answers for the static page: site/data.js, loaded by site/index.html from disk or GitHub Pages.

    python -m crosstalk.export_page --store build/crosstalk.rl --out site/data.js
    python -m crosstalk.export_page --store fixtures/tiny.rl --out site/data.js        the fixture, bannered

The page reads `window.CROSSTALK` from a script file instead of fetching JSON, so it renders from file:// with no
server. Everything comes from lane A's query files, run read-only through relate-db. The file names the store by its
file name and SHA-256 only, never a local path, and carries no timestamp, so two exports of one store are identical.

Worked paths lead the page. Without --worked, the export picks, for each family, the first clip (by uid) of the
benchmark that shares a source with the training split named in WORKED_DEFAULTS.

Every figure names the query file behind it and a command that reruns it, and the page says which relate and which
commit exported it. Each matrix cell carries its relation, from the two splits' roles, and two labels: inherited for
the three cells that hold by construction, inferred for the WavCaps AudioSet-SL cells whose level uses a start second.

The model view is query 06 as the page and `crosstalk model` show it: per model, the benchmarks it reports with the
range's two named ends (confirmed whole splits and all stated splits; the JSON keys stay low and high), every training edge with its quote and the count through it, the reported numbers with the
paper's own caveats, and the training data the graph cannot hold. That last part is not in the store: it is the
`dropped` list of the model recount's answer file (oracle/model_unions.json for the real store,
fixtures/tiny/model_unions.json for the fixture), used only after the file's unions match query 06's on this store.
Models come in MODEL_ORDER: the five with both sides quoted, then the two marked partial.

The export also writes:
- the published-number strip: each number crosstalk/check.py compares with a paper, beside Relate's own count;
- per matrix cell, the first clips query 07 lists, so a click on the cell shows them. Clotho columns list none:
  Clotho clip ids are file names its uploaders wrote;
- site/path.html, the lead worked path drawn by relate.viz render_html, with its ids made stable so two exports of
  one store and one commit are identical;
- tier 2, the uploader hop: query 04 for each benchmark in check.py's TIER2 against FSD50K dev, with the clips the
  hop cannot check because no dataset names their recording's uploader. It needs query 04 and a class map
  (`--class-map`, default class_map.csv). A store under fixtures/ gets no tier 2 unless a class map is named,
  because class_map.csv describes the real datasets' classes.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from crosstalk import tier2
from crosstalk.check import PUBLISHED, TIER2, TIER2_TRAIN, cell_key
from crosstalk.log import log_event, new_run_id
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT, open_store, relate_version, run_file

QUERIES = REPO_ROOT / "queries"
FIXTURES = REPO_ROOT / "fixtures"
# (benchmark, training split): ESC-50 in FSD50K train is Pengi's and CLAP 2022's pair (LAION-CLAP published it);
# AudioCaps test in VGGSound train is a YouTube overlap that no dataset's construction explains (owner's choice, Dec 11).
# Worked paths stay away from Clotho, whose clip ids are file names written by uploaders.
WORKED_DEFAULTS = [("esc50", "fsd50k_train"), ("audiocaps_test", "vggsound_train")]
CELL_KEYS = ("train_split", "eval_split", "level", "eval_items_affected", "eval_split_size", "shared_sources")

# Cells that hold by construction: AudioCaps is cut from AudioSet unbalanced (975 of 975 test clips, 495 of 495 val),
# and WavCaps AudioSet-SL is AudioSet's strong-label set, evaluation segments included (schema.md).
INHERITED = {
    ("audioset_unbalanced", "audiocaps_test"): "AudioCaps is cut from AudioSet's unbalanced train set, so every clip "
                                               "comes from a video that set holds.",
    ("audioset_unbalanced", "audiocaps_val"): "AudioCaps is cut from AudioSet's unbalanced train set, so every clip "
                                              "comes from a video that set holds.",
    ("wavcaps_as", "audioset_eval"): "WavCaps AudioSet-SL captions AudioSet's strong-label set, which includes "
                                     "evaluation segments.",
}
# WavCaps AudioSet-SL names a video but no start; the adapter borrows the start from AudioSet's tables, so a count at
# a level that compares starts is inferred (crosstalk/adapters/youtube/wavcaps_as.py).
INFERRED_SPLITS = {"wavcaps_as"}
INFERRED_LEVELS = {"start", "window"}
INFERRED_NOTE = ("WavCaps AudioSet-SL gives a video but no start second; the start is taken from AudioSet's tables, "
                 "so this count is inferred.")
RELATIONS = {("training", "benchmark"): "contamination risk", ("validation", "benchmark"): "validation overlap",
             ("benchmark", "benchmark"): "benchmark overlap"}


def relation(train_split: str, eval_split: str) -> str:
    """The relation a cell shows, from the two splits' roles. A fold row is a benchmark against its own folds."""
    if train_split not in SPLITS:
        return "fold overlap"
    roles = (SPLITS[train_split].role, SPLITS[eval_split].role)
    return RELATIONS.get(roles, "validation overlap" if "validation" in roles else "benchmark overlap")

MODEL_QUERY = QUERIES / "06-model-exposure.cypher"
REAL_UNIONS = REPO_ROOT / "oracle" / "model_unions.json"
FIXTURE_UNIONS = FIXTURES / "tiny" / "model_unions.json"
UNION_KEYS = ("model", "benchmark", "low", "high", "benchmark_size", "cleaned")
# schema.md, "Download shrinkage keeps coverage full": each YouTube row carries the note for its dataset. WavCaps
# AudioSet-SL ships its audio, so its rows get none.
DOWNLOAD_NOTES = {
    "audioset": "Counted on today's AudioSet lists. Papers that downloaded AudioSet got fewer videos than the lists "
                "hold (CAV-MAE: 1,772,023 AudioSet-2M training samples), so if the lists have not changed since, "
                "this count is an upper bound.",
    "audiocaps": "Counted on today's AudioCaps lists. LTU downloaded 46,462 train and val clips, fewer than the lists "
                 "hold, so if the lists have not changed since, this count is an upper bound.",
    "vggsound": "Counted on today's VGGSound list. The papers used 183,727 training clips, 3 fewer than its 183,730 "
                "train rows, so if the list has not changed since, this count is an upper bound.",
}
# schema.md: a TRAINED_ON edge to a benchmark split comes from a successor paper's account.
SUCCESSOR_LABEL = "in the training data, per the successor paper"
SUCCESSOR_NOTE = "The model's own paper does not list this split; the quote is the successor paper's sentence."
NOT_IN_GRAPH_NOTES = {
    "private crawl": "The model also trained on its own Freesound crawl. A private crawl cannot be matched by ID, so "
                     "no count includes it.",
    "not in the graph": "The model also trained on data the graph does not hold, so no count includes it.",
}
CLIP_SAMPLE = 10
WITHHELD_SPLITS = {"clotho_dev", "clotho_val", "clotho_eval"}
CLOTHO_SPLITS = {name for name, info in SPLITS.items() if info.dataset == "clotho"}
WITHHELD_NOTE = ("Clotho clip ids are file names its uploaders wrote, so the page lists none. crosstalk audit lists "
                 "them on your machine.")
PATH_FILE = "path.html"
# The lead worked path as a graph: the clip and its split, its source, every clip of another split cut from that
# source with that split, and the models that say they trained on it. One statement for relate.viz to draw.
PATH_QUERY = """MATCH p = (e:Clip {uid: $uid})-[:IN_SPLIT]->(:Split)
OPTIONAL MATCH q = (e)-[:CUT_FROM|FROM_VIDEO]->(:Recording|Video)<-[:CUT_FROM|FROM_VIDEO]-(t:Clip)-[:IN_SPLIT]->(s:Split)
WHERE t <> e
OPTIONAL MATCH r = (:Model)-[:TRAINED_ON]->(s)
RETURN p, q, r"""
PATH_CAPTIONS = {"Clip": "uid", "Split": "name", "Model": "name", "Recording": "fsid", "Video": "ytid"}
# Design s10 item 4: the range's two ends are named, not called low and high, because a YouTube row can be an upper
# bound or no bound. The JSON keys stay low and high: they are data keys, not prose.
CONFIRMED_END = "confirmed whole splits"
STATED_END = "all stated splits"
RANGE_NOTE = ("A benchmark clip counts when it shares a source with a clip of the training data the paper names. "
              f"\"{CONFIRMED_END}\" counts the splits a paper names in full and confirms; \"{STATED_END}\" counts every "
              "split it says it trained on, including partial, unclear and subset claims.")
# Plan B9 and decision 3: the five models with both sides quoted first, in the design's order, then the two whose
# training side names a dataset but no split or filter, marked partial. A model not listed follows, by name.
MODEL_ORDER = ("Pengi", "Microsoft CLAP 2022", "LTU", "AudioLDM-L-Full", "CAV-MAE", "Microsoft CLAP 2023", "GAMA")
PARTIAL_MODELS = {"Microsoft CLAP 2023", "GAMA"}
PARTIAL_NOTE = "Partial: the paper names its training datasets but not the split or filter for each."


def model_order(name: str) -> tuple[int, str]:
    """Sort key for model names: MODEL_ORDER first, any other model after it by name."""
    return (MODEL_ORDER.index(name), "") if name in MODEL_ORDER else (len(MODEL_ORDER), name)


class ExportError(RuntimeError):
    """The page data could not be made. The message says why."""


def _plain(rows) -> list[dict]:
    return [dict(row) for row in rows]   # relate-db rows are not plain dicts


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _cells(rows: list[dict]) -> list[dict]:
    cells = []
    for row in rows:
        cell = {key: row[key] for key in CELL_KEYS}
        pair = (cell["train_split"], cell["eval_split"])
        inferred = cell["train_split"] in INFERRED_SPLITS and cell["level"] in INFERRED_LEVELS
        cells.append({**cell, "relation": relation(*pair), "inherited": INHERITED.get(pair),
                      "inferred": INFERRED_NOTE if inferred else None})
    return sorted(cells, key=lambda cell: (cell["level"], cell["train_split"], cell["eval_split"]))


def _commit() -> str | None:
    """The commit the export ran at, or None outside a git checkout."""
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                                timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None if result.returncode == 0 else None


def _store_arg(store: Path) -> str:
    """How a command names the store: its path inside the repo, else its file name. Never a local path."""
    try:
        return store.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return store.name


def figures(store: Path) -> dict[str, dict]:
    """Each figure's query file and a command that reruns it on this store."""
    db = _store_arg(store)

    def relate(query: str) -> str:
        return f".relate/bin/relate query --database {db} --read-only < {query}"

    return {
        "worked": {"query_file": "queries/03-proof-path.cypher", "command": f"crosstalk explain <uid> --store {db}"},
        "matrix_freesound": {"query_file": "queries/01-matrix-freesound.cypher",
                             "command": relate("queries/01-matrix-freesound.cypher")},
        "matrix_youtube": {"query_file": "queries/02-matrix-youtube.cypher",
                           "command": relate("queries/02-matrix-youtube.cypher")},
        "benchmark_pairs": {"query_file": "queries/08-benchmark-overlap.cypher",
                            "command": relate("queries/08-benchmark-overlap.cypher")},
        "folds": {"query_file": "queries/09-fold-overlap.cypher", "command": relate("queries/09-fold-overlap.cypher")},
        "coverage": {"query_file": "queries/05-exclusion-coverage.cypher",
                     "command": relate("queries/05-exclusion-coverage.cypher")},
        "splits": {"query_file": "queries/checks/split-sizes.cypher",
                   "command": relate("queries/checks/split-sizes.cypher")},
        "models": {"query_file": "queries/06-model-exposure.cypher",
                   "command": f"crosstalk model <name> --store {db}"},
        "cell_clips": {"query_file": "queries/07-audit-manifest.cypher",
                       "command": f"crosstalk audit --eval <benchmark> --train <split> --store {db}"},
        "published": {"query_file": "crosstalk/check.py",
                      "command": f"crosstalk check --store {db} --only published-freesound,published"},
        "tier2": {"query_file": "queries/04-uploader-hop.cypher",
                  "command": f"crosstalk check --store {db} --only tier2"},
        "path_view": {"query_file": "crosstalk/export_page.py", "statement": PATH_QUERY,
                      "command": f"python -m crosstalk.export_page --store {db}"},
    }


def _cell_clips(conn, cells: list[dict]) -> dict[str, dict]:
    """Per (training split, benchmark) pair with a cell: the first CLIP_SAMPLE affected uids and their count."""
    pairs: dict[str, set[str]] = {}
    for cell in cells:
        if cell["eval_items_affected"]:
            pairs.setdefault(cell["eval_split"], set()).add(cell["train_split"])
    found: dict[str, dict] = {}
    for eval_split in sorted(pairs):
        if eval_split in WITHHELD_SPLITS:
            for train in pairs[eval_split]:
                found[f"{train}|{eval_split}"] = {"clips": [], "total": None, "withheld": WITHHELD_NOTE}
            continue
        (rows,) = run_file(conn, QUERIES / "07-audit-manifest.cypher",
                           {"train": sorted(pairs[eval_split]), "eval": eval_split, "clip_ids": None})
        by_train: dict[str, set[str]] = {}
        for row in rows:
            by_train.setdefault(row["train_split"], set()).add(row["eval_uid"])
        for train in sorted(pairs[eval_split]):
            uids = sorted(by_train.get(train, set()))
            found[f"{train}|{eval_split}"] = {"clips": uids[:CLIP_SAMPLE], "total": len(uids), "withheld": None}
    return found


def _published(conn, cells: list[dict], view: dict) -> list[dict]:
    """The numbers crosstalk/check.py compares with papers, each beside the count this store gives."""
    values = {cell_key(c["train_split"], c["eval_split"], c["level"]): c["eval_items_affected"] for c in cells}
    for entry in view["models"]:
        for bench in entry["benchmarks"]:
            for row in bench["per_edge"]:
                values[f"{entry['name'].lower()} {row['train_split']} x {bench['benchmark']}"] = row["affected"]
    if any(key.startswith("wavcaps_list ") for _, key, _, _ in PUBLISHED):
        (agreement,) = run_file(conn, QUERIES / "checks" / "wavcaps-list-agreement.cypher")
        for name, value in (dict(agreement[0]) if agreement else {}).items():
            values[f"wavcaps_list {name}"] = int(value)
    return [{"key": key, "published": number, "relate": values.get(key, 0), "citation": citation,
             "matches": values.get(key, 0) == number} for _, key, number, citation in PUBLISHED]


def render_path(store: Path, uid: str) -> str:
    """The worked path through `uid` as standalone HTML from relate.viz render_html, with stable ids."""
    from relate.viz import render_html, to_visualization_graph

    conn = open_store(store)
    try:
        rows = conn.execute(PATH_QUERY, {"uid": uid}).fetchall()
        graph = to_visualization_graph(rows, node_caption=PATH_CAPTIONS)
    finally:
        conn.close()
    html = render_html(graph, height="460px").data
    digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()[:12]
    html = re.sub(r"neo4j-viz-data-[0-9a-f]+-[0-9a-f]+", f"neo4j-viz-data-{digest}", html)
    return re.sub(r"neo4j-viz-[0-9a-f]{12}\b", f"neo4j-viz-{digest}", html)


def _clotho_among(conn, uids: set[str]) -> set[str]:
    """The uids in `uids` of a clip in a Clotho split, read from the store's splits."""
    if not uids:
        return set()
    rows = conn.execute("MATCH (c:Clip)-[:IN_SPLIT]->(s:Split) WHERE c.uid IN $uids AND s.name IN $splits "
                        "RETURN DISTINCT c.uid AS uid", {"uids": sorted(uids), "splits": sorted(CLOTHO_SPLITS)})
    return {row["uid"] for row in rows.fetchall()}


def _refuse_clotho_clips(conn, paths: list[dict], clips: dict[str, dict], run_id: str) -> None:
    """Stop before writing when a worked path, the drawn path or a cell's clip list would carry a Clotho clip."""
    for number, path in enumerate(paths, start=1):
        listed = {path["uid"]} | {row[key] for row in path["paths"] for key in ("eval_uid", "train_uid") if row[key]}
        if number == 1:   # path.html draws every clip of the lead path's sources, its own split's included
            listed |= {row["uid"] for row in conn.execute(
                "MATCH (e:Clip {uid: $uid})-[:CUT_FROM|FROM_VIDEO]->()<-[:CUT_FROM|FROM_VIDEO]-(t:Clip) "
                "RETURN DISTINCT t.uid AS uid", {"uid": path["uid"]}).fetchall()}
        refused = _clotho_among(conn, listed)
        if refused:
            asked_is_clotho = path["uid"] in refused
            log_event(run_id, "export", "clotho_refused", worked_path=number, asked_is_clotho=asked_is_clotho,
                      refused=len(refused))
            # Name the uid that was asked for, unless it is itself a Clotho clip id.
            asked = f"worked path {number}" if asked_is_clotho else f"worked path {path['uid']}"
            raise ExportError(f"{asked}: {len(refused)} clip{'s' if len(refused) != 1 else ''} of a Clotho split "
                              "would be listed on the page; Clotho clip ids are not published, so name another clip")
    refused = _clotho_among(conn, {uid for entry in clips.values() for uid in entry["clips"]})
    if refused:
        log_event(run_id, "export", "clotho_refused", worked_path=None, cell_clips=True, refused=len(refused))
        raise ExportError(f"cell clips: {len(refused)} clip{'s' if len(refused) != 1 else ''} of a Clotho split "
                          "would be listed on the page; Clotho clip ids are not published")


def _default_worked(conn) -> list[str]:
    chosen = []
    for eval_split, train_split in WORKED_DEFAULTS:
        (rows,) = run_file(conn, QUERIES / "07-audit-manifest.cypher",
                           {"train": [train_split], "eval": eval_split, "clip_ids": None})
        if rows:
            chosen.append(min(row["eval_uid"] for row in rows))
    return chosen


def default_unions(store: Path) -> Path:
    """The model recount's answer file that belongs with a store: the fixture's for a store under fixtures/."""
    return FIXTURE_UNIONS if FIXTURES.resolve() in Path(store).resolve().parents else REAL_UNIONS


def default_class_map(store: Path) -> Path | None:
    """The class map that belongs with a store: class_map.csv, which describes the real datasets' classes, for a
    store outside fixtures/. A fixture export has no tier 2 unless a class map is named."""
    return None if FIXTURES.resolve() in Path(store).resolve().parents else tier2.CLASS_MAP


def _tier2(conn, class_map: Path | None, run_id: str) -> dict | None:
    """Query 04 for each benchmark of check.py's TIER2 against FSD50K dev, or None without the query or a map."""
    if class_map is None or not class_map.is_file() or not tier2.QUERY.is_file():
        log_event(run_id, "export", "tier2_skipped", class_map=class_map.name if class_map else None,
                  query=tier2.QUERY.is_file())
        return None
    mapping, train = tier2.load_class_map(class_map), list(TIER2_TRAIN)
    rows = []
    for eval_split, *_ in TIER2:
        counts = tier2.uploader_hop(conn, mapping, train, eval_split, run_id, "export")
        rows.append({"eval_split": eval_split, "train": train, "eval_items_affected": counts["eval_items_affected"],
                     "eval_recordings": counts["eval_recordings"],
                     "eval_items_no_uploader": tier2.no_uploader(conn, train, eval_split, run_id, "export")})
    return {"rows": rows}


def _dropped(unions: Path | None, union_rows: list[dict]) -> list[dict]:
    """The answer file's dropped rows, once its unions match query 06's for the same models."""
    if unions is None:
        return []
    if not unions.exists():
        raise ExportError(f"{unions} does not exist; name the model recount's answer file with --unions")
    recount = json.loads(unions.read_text(encoding="utf-8"))
    names = {row["model"] for row in union_rows}
    theirs = sorted((tuple(row[key] for key in UNION_KEYS) for row in recount["unions"] if row["model"] in names))
    ours = sorted(tuple(row[key] for key in UNION_KEYS) for row in union_rows)
    if theirs != ours:
        raise ExportError(f"{unions.name} does not match this store's query 06 counts, so its list of training data "
                          "outside the graph may not belong to this store")
    return [row for row in recount["dropped"] if row["model"] in names]


def _edge(row: dict) -> dict:
    info = SPLITS[row["train_split"]]
    return {"edge_id": row["edge_id"], "train_split": row["train_split"], "status": row["status"],
            "coverage": row["coverage"], "exposure_type": row["exposure_type"], "quote": row["quote"],
            "url": row["url"], "counts_in_low": row["status"] == "confirmed" and row["coverage"] == "full",
            "note": DOWNLOAD_NOTES.get(info.dataset) if info.family == "youtube" else None,
            "successor": info.role == "benchmark"}


def model_view(conn, model: str | None = None, unions: Path | None = None) -> dict:
    """Query 06, one model or all, shaped per model. `unions` adds the training data the graph does not hold."""
    edge_rows, union_rows, strip_rows, report_rows = ([dict(row) for row in rows]
                                                      for rows in run_file(conn, MODEL_QUERY, {"model": model}))
    models: dict[str, dict] = {}
    for row in union_rows:
        entry = models.setdefault(row["model"], {
            "name": row["model"], "partial": row["model"] in PARTIAL_MODELS,
            "overlap_statement": row["overlap_statement"], "overlap_url": row["overlap_url"], "edges": [], "benchmarks": [], "not_in_graph": []})
        entry["benchmarks"].append({"benchmark": row["benchmark"], "low": row["low"], "high": row["high"],
                                    "benchmark_size": row["benchmark_size"], "cleaned": row["cleaned"],
                                    "per_edge": [], "metrics": []})
    benchmark_of = {(name, b["benchmark"]): b for name, entry in models.items() for b in entry["benchmarks"]}
    for row in edge_rows:
        entry = models[row["model"]]
        if not any((e["edge_id"], e["train_split"]) == (row["edge_id"], row["train_split"]) for e in entry["edges"]):
            entry["edges"].append(_edge(row))
        benchmark_of[(row["model"], row["benchmark"])]["per_edge"].append(
            {"edge_id": row["edge_id"], "train_split": row["train_split"], "affected": row["affected"]})
    for row in report_rows:
        benchmark_of[(row["model"], row["benchmark"])]["metrics"].append(
            {"metric": row["metric"], "value": row["value"], "setting": row.get("setting"),   # when query 06 has it
             "caveat": row["caveat"], "quote": row["report_quote"],
             "url": row["report_url"]})
    for row in _dropped(unions, union_rows):
        models[row["model"]]["not_in_graph"].append(
            {"table_split": row["table_split"], "reason": row["reason"],
             "note": NOT_IN_GRAPH_NOTES.get(row["reason"], NOT_IN_GRAPH_NOTES["not in the graph"])})
    for entry in models.values():
        entry["edges"].sort(key=lambda e: (e["edge_id"], e["train_split"]))
    return {"models": [models[name] for name in sorted(models, key=model_order)], "strip": strip_rows}


def read_model_view(store: Path, model: str | None = None, unions: Path | None = None) -> dict:
    """model_view on a store path, opened read-only and closed again."""
    conn = open_store(store)
    try:
        return model_view(conn, model, unions)
    finally:
        conn.close()


def model_names(store: Path) -> list[str]:
    """Every model with a REPORTS edge: the models the view has a count for."""
    conn = open_store(store)
    try:
        rows = conn.execute("MATCH (m:Model)-[:REPORTS]->(:Split) RETURN DISTINCT m.name AS name").fetchall()
    finally:
        conn.close()
    return sorted((row["name"] for row in rows), key=model_order)


def _worked_models(paths: list[dict], view: dict) -> list[dict]:
    """For each model on a worked path: does it report the path's benchmark, and with what range."""
    benchmarks = {(entry["name"], b["benchmark"]): b for entry in view["models"] for b in entry["benchmarks"]}
    found = []
    for row in paths:
        if not row["model"] or any(m["model"] == row["model"] for m in found):
            continue
        reported = benchmarks.get((row["model"], row["eval_split"]))
        found.append({"model": row["model"], "benchmark": row["eval_split"], "reports": reported is not None,
                      "low": reported["low"] if reported else None, "high": reported["high"] if reported else None,
                      "benchmark_size": reported["benchmark_size"] if reported else None})
    return found


def collect(store: Path, worked: list[str] | None = None, unions: Path | None = None,
            class_map: Path | None = None, run_id: str = "export") -> dict:
    """Everything the page shows, as one JSON-ready dict. `unions` defaults to the store's answer file, and
    `class_map` to the store's class map; the data has a `tier2` key only when query 04 and a class map exist."""
    store = Path(store)
    if not store.exists():
        raise ExportError(f"{store} does not exist")
    unions = default_unions(store) if unions is None else unions
    if class_map is not None and not Path(class_map).is_file():
        raise ExportError(f"{class_map} does not exist; name the class map for tier 2 with --class-map")
    class_map = default_class_map(store) if class_map is None else Path(class_map)
    conn = open_store(store)
    try:
        (sizes,) = run_file(conn, QUERIES / "checks" / "split-sizes.cypher")
        freesound = run_file(conn, QUERIES / "01-matrix-freesound.cypher")
        youtube = run_file(conn, QUERIES / "02-matrix-youtube.cypher")
        benchmark = run_file(conn, QUERIES / "08-benchmark-overlap.cypher")
        folds = run_file(conn, QUERIES / "09-fold-overlap.cypher")
        lists, dcase = run_file(conn, QUERIES / "05-exclusion-coverage.cypher")
        counts = conn.execute("MATCH (n) RETURN count(n) AS n").fetchall()[0]["n"]
        edges = conn.execute("MATCH ()-[r]->() RETURN count(r) AS n").fetchall()[0]["n"]
        uids = worked if worked else _default_worked(conn)
        paths = []
        for clip_uid in uids:
            (rows,) = run_file(conn, QUERIES / "03-proof-path.cypher", {"uid": clip_uid})
            if not rows:
                raise ExportError(f"worked path {clip_uid}: no such clip in {store.name}")
            paths.append({"uid": clip_uid, "paths": _plain(rows)})
        view = model_view(conn, None, unions)
        all_cells = [row for rows in freesound + youtube for row in rows]
        clips = _cell_clips(conn, all_cells)
        _refuse_clotho_clips(conn, paths, clips, run_id)
        # check.py reads the published numbers from all four cell queries; benchmark pairs carry FSD50K eval's
        published = _published(conn, all_cells + [row for rows in benchmark + folds for row in rows], view)
        hop = _tier2(conn, class_map, run_id)
    finally:
        conn.close()
    size_of = {row["split"]: row["size"] for row in sizes}
    resolved = store.resolve()
    return {
        **({"tier2": hop} if hop else {}),
        "generated_by": "crosstalk/export_page.py",
        "store": {"file": store.name, "sha256": _sha256(store), "nodes": counts, "relationships": edges,
                  "fixture": FIXTURES.resolve() in resolved.parents},
        "relate_version": relate_version(),
        "commit": _commit(),
        "figures": figures(store),
        "splits": {name: {"dataset": info.dataset, "family": info.family, "role": info.role,
                          "matrix_row": info.matrix_row, "matrix_col": info.matrix_col, "size": size_of.get(name, 0)}
                   for name, info in SPLITS.items()},
        "matrix": {"freesound": _cells([row for rows in freesound for row in rows]),
                   "youtube": _cells([row for rows in youtube for row in rows])},
        "benchmark_pairs": sorted(({**_cells([row])[0], "family": row["family"]} for rows in benchmark for row in rows),
                                  key=lambda cell: (cell["family"], cell["level"], cell["train_split"],
                                                    cell["eval_split"])),
        "folds": _cells([row for rows in folds for row in rows]),
        "coverage": {
            "wavcaps": sorted(_plain(lists), key=lambda row: (row["train_split"], row["eval_split"], row["list_name"])),
            "dcase": sorted(_plain(dcase), key=lambda row: row["eval_split"]),
        },
        "worked": [{**path, "models": _worked_models(path["paths"], view)} for path in paths],
        "models": view["models"],
        "cell_clips": clips,
        "published": published,
        "path_view": {"uid": paths[0]["uid"], "file": PATH_FILE} if paths else None,
        "strip": view["strip"],
        "notes": {"range": RANGE_NOTE, "confirmed_end": CONFIRMED_END, "stated_end": STATED_END,
                  "partial": PARTIAL_NOTE, "successor_label": SUCCESSOR_LABEL, "successor": SUCCESSOR_NOTE},
    }


def write_data_js(data: dict, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False)
    out.write_text("// Written by crosstalk/export_page.py. Do not edit; export again.\n"
                   f"window.CROSSTALK = {text};\n", encoding="utf-8", newline="\n")


def read_data_js(path: Path) -> dict:
    """The dict inside a data.js file, for tests and checks."""
    text = Path(path).read_text(encoding="utf-8")
    start = text.index("window.CROSSTALK = ") + len("window.CROSSTALK = ")
    return json.loads(text[start:text.rindex(";")])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.export_page",
                                     description="Write site/data.js, the static page's data, from a store.")
    parser.add_argument("--store", type=Path, default=Path("build/crosstalk.rl"))
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "site" / "data.js")
    parser.add_argument("--worked", action="append", metavar="UID",
                        help="a clip uid for a worked path (repeatable); default: one per family, see WORKED_DEFAULTS")
    parser.add_argument("--unions", type=Path,
                        help="the model recount's answer file, for the training data the graph does not hold "
                             "(default: fixtures/tiny/model_unions.json for a store under fixtures/, else "
                             "oracle/model_unions.json)")
    parser.add_argument("--class-map", type=Path,
                        help="the class map for tier 2 (default: class_map.csv; a store under fixtures/ gets no "
                             "tier 2 unless this names one, such as fixtures/tiny/class_map.csv)")
    args = parser.parse_args(argv)
    run_id = new_run_id()
    try:
        data = collect(args.store, args.worked, args.unions, args.class_map, run_id)
    except ExportError as error:
        print(f"crosstalk export_page: {error}", file=sys.stderr)
        return 1
    write_data_js(data, args.out)
    if data["path_view"]:
        (args.out.parent / PATH_FILE).write_text(render_path(args.store, data["path_view"]["uid"]), encoding="utf-8",
                                                 newline="\n")
    log_event(run_id, "export", "page_data", store=data["store"]["file"], sha256=data["store"]["sha256"],
              out=str(args.out), cells=len(data["matrix"]["freesound"]) + len(data["matrix"]["youtube"]),
              worked=[path["uid"] for path in data["worked"]], models=len(data["models"]),
              tier2_rows=len(data["tier2"]["rows"]) if "tier2" in data else None, fixture=data["store"]["fixture"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
