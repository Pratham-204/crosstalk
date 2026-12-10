"""Export the store's answers for the static page: site/data.js, loaded by site/index.html from disk or GitHub Pages.

    python -m crosstalk.export_page --store build/crosstalk.rl --out site/data.js
    python -m crosstalk.export_page --store fixtures/tiny.rl --out site/data.js        the fixture, bannered

The page reads `window.CROSSTALK` from a script file instead of fetching JSON, so it renders from file:// with no
server. Everything comes from lane A's query files, run read-only through relate-db. The file names the store by its
file name and SHA-256 only, never a local path, and carries no timestamp, so two exports of one store are identical.

Worked paths lead the page. Without --worked, the export picks, for each family, the first clip (by uid) of the
benchmark that shares a source with the training split named in WORKED_DEFAULTS.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from crosstalk.log import log_event, new_run_id
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT, open_store, relate_version, run_file

QUERIES = REPO_ROOT / "queries"
FIXTURES = REPO_ROOT / "fixtures"
# (benchmark, training split): ESC-50 in FSD50K train is Pengi's and CLAP 2022's pair (LAION-CLAP published it);
# AudioSet eval in WavCaps AudioSet-SL is the overlap the recon found no published count for.
WORKED_DEFAULTS = [("esc50", "fsd50k_train"), ("audioset_eval", "wavcaps_as")]
CELL_KEYS = ("train_split", "eval_split", "level", "eval_items_affected", "eval_split_size", "shared_sources")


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
    cells = [{key: row[key] for key in CELL_KEYS} for row in rows]
    return sorted(cells, key=lambda cell: (cell["level"], cell["train_split"], cell["eval_split"]))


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
