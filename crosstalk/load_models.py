"""Load the model table into a built store: Model nodes and their four edge types.

    python -m crosstalk.load_models --store build/crosstalk.rl

`models.csv` has one row per claim a paper makes. A `trained_on` row names a table split, which `split_map.csv`
turns into one or more graph splits; the other roles name a graph split or an exclusion list directly. Every row
is checked before anything is written, and an error names the CSV line (the header is line 1). Loading clears
the models already in the store first, so a second run leaves the same store as the first.

relate creates nothing, and raises nothing, when a MATCH inside an UNWIND batch finds no node (measured on
1.5.0). So every split and list name is checked against the store before the write, and each batch's created
count is compared with the rows sent.
"""
import argparse
import csv
import sys
import time
from pathlib import Path
from typing import NamedTuple

from crosstalk.log import log_event, new_run_id
from crosstalk.store import open_store

COLUMNS = ("model", "paper_url", "role", "dataset", "split", "metric", "value", "quote", "quote_url", "status",
           "coverage", "exposure_type", "caveat")
ROLES = ("trained_on", "reports", "applied", "cleaned_against", "overlap_statement")
STATUSES = ("confirmed", "partial", "unclear")
COVERAGES = ("full", "subset")
EXPOSURE_TYPES = ("audio and labels", "audio and captions", "audio only", "self-supervised")
EDGE_TYPES = ("TRAINED_ON", "REPORTS", "APPLIED", "CLEANED_AGAINST")

_CREATE_MODELS = """
UNWIND $rows AS r
CREATE (m:Model {name: r.name, paper_url: r.paper_url, overlap_statement: r.overlap_statement,
                 overlap_statement_url: r.overlap_statement_url})
RETURN count(*) AS created"""
_CREATE_EDGES = {
    "TRAINED_ON": """
UNWIND $rows AS r
MATCH (m:Model {name: r.model}) MATCH (s:Split {name: r.target})
CREATE (m)-[:TRAINED_ON {status: r.status, coverage: r.coverage, exposure_type: r.exposure_type, quote: r.quote,
                         url: r.url, edge_id: r.edge_id}]->(s)
RETURN count(*) AS created""",
    "REPORTS": """
UNWIND $rows AS r
MATCH (m:Model {name: r.model}) MATCH (s:Split {name: r.target})
CREATE (m)-[:REPORTS {metric: r.metric, value: r.value, setting: r.setting, caveat: r.caveat, quote: r.quote,
                      url: r.url}]->(s)
RETURN count(*) AS created""",
    "APPLIED": """
UNWIND $rows AS r
MATCH (m:Model {name: r.model}) MATCH (l:ExclusionList {name: r.target})
CREATE (m)-[:APPLIED {quote: r.quote, url: r.url}]->(l)
RETURN count(*) AS created""",
    "CLEANED_AGAINST": """
UNWIND $rows AS r
MATCH (m:Model {name: r.model}) MATCH (s:Split {name: r.target})
CREATE (m)-[:CLEANED_AGAINST {quote: r.quote, url: r.url}]->(s)
RETURN count(*) AS created""",
}


class ModelsError(ValueError):
    """The model table or the split map cannot be loaded. The message names the CSV line."""


class _Target(NamedTuple):
    graph_split: str
    coverage: str      # full | subset | none
    fallback: bool


class _Plan(NamedTuple):
    models: list[dict]
    edges: dict[str, list[dict]]
    dropped: int


def _read_split_map(path: Path) -> dict[str, list[_Target]]:
    targets: dict[str, list[_Target]] = {}
    with Path(path).open(encoding="utf-8", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            coverage = (row.get("coverage") or "").strip()
            if coverage not in (*COVERAGES, "none"):
                raise ModelsError(f"{path} line {line}: coverage {coverage!r}; must be full, subset or none")
            targets.setdefault(row["table_split"].strip(), []).append(
                _Target((row.get("graph_split") or "").strip(), coverage, (row.get("fallback") or "").strip() == "yes"))
    return targets


def _graph_targets(table_split: str, split_map: dict[str, list[_Target]], store_splits: set[str]) -> list[_Target] | None:
    """The graph splits one table split loads to, or None when the map says to drop the row."""
    entries = split_map.get(table_split)
    if entries is None:
        if table_split not in store_splits:
            raise ModelsError(f"split {table_split!r} is not in split_map.csv and is not a split of the store")
        return [_Target(table_split, "full", False)]
    if any(entry.coverage == "none" for entry in entries):
        return None
    main = [entry for entry in entries if not entry.fallback and entry.graph_split in store_splits]
    if main:
        return main
    fallback = [entry for entry in entries if entry.fallback and entry.graph_split in store_splits]
    if fallback:
        return fallback
    raise ModelsError(f"split {table_split!r} maps to no split of the store "
                      f"({', '.join(entry.graph_split for entry in entries)})")


def _require(row: dict, *fields: str) -> None:
    for field in fields:
        if not row[field]:
            raise ModelsError(f"{field} is empty on a {row['role']} row")


def _plan(models_csv: Path, split_map: dict[str, list[_Target]], store_splits: set[str], store_lists: set[str],
          run_id: str) -> _Plan:
    """Read and check every row. Nothing is written here."""
    models: dict[str, dict] = {}
    statement_line: dict[str, int] = {}
    edges: dict[str, list[dict]] = {edge_type: [] for edge_type in EDGE_TYPES}
    dropped = 0
    with Path(models_csv).open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise ModelsError(f"{models_csv} line 1: missing column {', '.join(missing)}")
        line = 1
        for line, raw in enumerate(reader, start=2):
            row = {column: (raw.get(column) or "").strip() for column in COLUMNS}
            try:
                _require(row, "model", "role")
                if row["role"] not in ROLES:
                    raise ModelsError(f"role {row['role']!r}; must be one of {', '.join(ROLES)}")
                model = models.setdefault(row["model"], {"name": row["model"], "paper_url": row["paper_url"],
                                                         "overlap_statement": None, "overlap_statement_url": None})
                if row["paper_url"] and model["paper_url"] and row["paper_url"] != model["paper_url"]:
                    raise ModelsError(f"paper_url differs from an earlier row of {row['model']}")
                model["paper_url"] = model["paper_url"] or row["paper_url"]
                _require(row, "quote", "quote_url")
                base = {"model": row["model"], "quote": row["quote"], "url": row["quote_url"]}
                if row["role"] == "overlap_statement":
                    if row["model"] in statement_line:
                        raise ModelsError(f"{row['model']} already has an overlap_statement row on line "
                                          f"{statement_line[row['model']]}")
                    statement_line[row["model"]] = line
                    model["overlap_statement"], model["overlap_statement_url"] = row["quote"], row["quote_url"]
                elif row["role"] == "trained_on":
                    _require(row, "split", "status", "exposure_type")
                    if row["status"] not in STATUSES:
                        raise ModelsError(f"status {row['status']!r}; must be one of {', '.join(STATUSES)}")
                    if row["exposure_type"] not in EXPOSURE_TYPES:
                        raise ModelsError(f"exposure_type {row['exposure_type']!r}; must be one of {', '.join(EXPOSURE_TYPES)}")
                    if row["coverage"] and row["coverage"] not in COVERAGES:
                        raise ModelsError(f"coverage {row['coverage']!r}; must be empty, full or subset")
                    targets = _graph_targets(row["split"], split_map, store_splits)
                    if targets is None:
                        dropped += 1
                        log_event(run_id, "models", "row_dropped", line=line, model=row["model"],
                                  table_split=row["split"], reason="split_map coverage none")
                        continue
                    for target in targets:
                        edges["TRAINED_ON"].append({**base, "target": target.graph_split, "status": row["status"],
                                                    "coverage": row["coverage"] or target.coverage,
                                                    "exposure_type": row["exposure_type"], "edge_id": line})
                elif row["role"] == "reports":
                    _require(row, "split", "metric", "value")
                    if row["split"] not in store_splits:
                        raise ModelsError(f"split {row['split']!r} is not a split of the store")
                    try:
                        value = float(row["value"])
                    except ValueError:
                        raise ModelsError(f"value {row['value']!r} is not a number") from None
                    edges["REPORTS"].append({**base, "target": row["split"], "metric": row["metric"], "value": value,
                                             "setting": row["dataset"] or None, "caveat": row["caveat"] or None})
                else:   # applied, cleaned_against
                    _require(row, "split")
                    if row["status"] != "confirmed":
                        raise ModelsError(f"status {row['status']!r}; a {row['role']} row must be confirmed")
                    known, kind = (store_lists, "an exclusion list") if row["role"] == "applied" else (store_splits, "a split")
                    if row["split"] not in known:
                        raise ModelsError(f"{row['split']!r} is not {kind} of the store")
                    edges[row["role"].upper()].append({**base, "target": row["split"]})
            except ModelsError as error:
                log_event(run_id, "models", "invalid", file=str(models_csv), line=line, reason=str(error))
                raise ModelsError(f"{models_csv} line {line}: {error}") from None
    log_event(run_id, "models", "file_read", file=str(models_csv), rows=line - 1)
    for name, model in models.items():
        if model["overlap_statement"] is None:
            log_event(run_id, "models", "invalid", file=str(models_csv), model=name, reason="no overlap_statement row")
            raise ModelsError(f"{models_csv}: {name} has no overlap_statement row; every model needs exactly one")
    return _Plan(list(models.values()), edges, dropped)


def _names(conn, label: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"MATCH (n:{label}) RETURN n.name AS name").fetchall()}


def _create(conn, statement: str, rows: list[dict], what: str) -> int:
    if not rows:
        return 0
    created = conn.execute(statement, {"rows": rows}).fetchall()[0]["created"]
    if created != len(rows):
        raise ModelsError(f"{what}: relate created {created} of {len(rows)}")
    return created


def load_models(store: Path, models_csv: Path, split_map: Path, run_id: str) -> dict[str, int]:
    """Load `models_csv` into `store` and return what was created: Model nodes and edges by type."""
    started = time.monotonic()
    conn = open_store(Path(store), read_only=False)
    try:
        plan = _plan(Path(models_csv), _read_split_map(Path(split_map)), _names(conn, "Split"),
                     _names(conn, "ExclusionList"), run_id)
        cleared = conn.execute("MATCH (m:Model) RETURN count(m) AS n").fetchall()[0]["n"]
        if cleared:
            conn.execute("MATCH (m:Model) DETACH DELETE m")
            log_event(run_id, "models", "cleared", store=str(store), models=cleared)
        created = {"Model": _create(conn, _CREATE_MODELS, plan.models, "Model nodes")}
        for edge_type in EDGE_TYPES:
            created[edge_type] = _create(conn, _CREATE_EDGES[edge_type], plan.edges[edge_type], f"{edge_type} edges")
    finally:
        conn.close()
    log_event(run_id, "models", "done", store=str(store), models=created["Model"],
              edges={edge_type: created[edge_type] for edge_type in EDGE_TYPES}, dropped=plan.dropped,
              seconds=round(time.monotonic() - started, 2))
    return created


def summary(created: dict[str, int]) -> str:
    return f"{created['Model']} models: " + ", ".join(f"{edge_type} {created[edge_type]}" for edge_type in EDGE_TYPES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.load_models", description="Load the model table into a store.")
    parser.add_argument("--store", type=Path, default=Path("build/crosstalk.rl"))
    parser.add_argument("--models", type=Path, default=Path("models/models.csv"))
    parser.add_argument("--split-map", type=Path, default=Path("models/split_map.csv"))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    try:
        created = load_models(args.store, args.models, args.split_map, run_id)
    except (ModelsError, OSError) as error:
        log_event(run_id, "models", "failed", store=str(args.store), reason=str(error))
        print(f"crosstalk load_models: {error}", file=sys.stderr)
        return 1
    print(f"loaded {summary(created)} into {args.store}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
