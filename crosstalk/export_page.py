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
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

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
    }


def _default_worked(conn) -> list[str]:
    chosen = []
    for eval_split, train_split in WORKED_DEFAULTS:
        (rows,) = run_file(conn, QUERIES / "07-audit-manifest.cypher",
                           {"train": [train_split], "eval": eval_split, "clip_ids": None})
        if rows:
            chosen.append(min(row["eval_uid"] for row in rows))
    return chosen


def collect(store: Path, worked: list[str] | None = None) -> dict:
    """Everything the page shows, as one JSON-ready dict."""
    store = Path(store)
    if not store.exists():
        raise ExportError(f"{store} does not exist")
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
    finally:
        conn.close()
    size_of = {row["split"]: row["size"] for row in sizes}
    resolved = store.resolve()
    return {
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
        "worked": paths,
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
    args = parser.parse_args(argv)
    run_id = new_run_id()
    try:
        data = collect(args.store, args.worked)
    except ExportError as error:
        print(f"crosstalk export_page: {error}", file=sys.stderr)
        return 1
    write_data_js(data, args.out)
    log_event(run_id, "export", "page_data", store=data["store"]["file"], sha256=data["store"]["sha256"],
              out=str(args.out), cells=len(data["matrix"]["freesound"]) + len(data["matrix"]["youtube"]),
              worked=[path["uid"] for path in data["worked"]], fixture=data["store"]["fixture"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
