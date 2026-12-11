"""Recount the model view from files alone: canonical rows, models/models.csv and models/split_map.csv.

    python -m oracle.model_unions --rows build/rows --out build/model_unions.json
    python -m oracle.model_unions --rows build/rows --out oracle/model_unions.json     the committed answer file

This is the reference query 06 is checked against (schema.md, "Recount files"), so it shares no code with the store,
the loader or the queries: it reads the row files with its own CSV code and imports only the split table and the log.

- A benchmark item is a clip of the benchmark split. It is affected through a training split when its source (the
  Freesound recording or the YouTube video, as queries 01 and 02 count) also has a clip in that split. A clip with no
  source (Clotho's "Not found") is never affected. A split is never compared with itself.
- Sources on any exclusion list the model APPLIED are left out of every count (s8 step 6; per edge too, my call).
- per_edge: one row per TRAINED_ON edge (a models.csv line and one graph split it maps to) and distinct benchmark the
  model reports, zeros included. edge_id is the models.csv line number, the header being line 1.
- unions: low is the union over the model's splits where at least one edge is confirmed with coverage full; high is
  the union over all of its TRAINED_ON splits. cleaned is true when the model has a CLEANED_AGAINST edge to it.
- A row the split map maps to none is listed in dropped. A table split that is neither in the map nor a split fails.
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from crosstalk.log import log_event, new_run_id
from crosstalk.schema import SPLITS

REPO_ROOT = Path(__file__).resolve().parent.parent
DROP_REASONS = {"freesound_unstated": "private crawl"}   # every other none row: not in the graph


class RecountError(ValueError):
    """The inputs cannot be recounted. The message names the file and line."""


@dataclass
class Edge:
    line: int
    model: str
    graph_split: str
    status: str
    coverage: str
    exposure_type: str


@dataclass
class Claims:
    edges: list[Edge] = field(default_factory=list)
    benchmarks: dict[str, list[str]] = field(default_factory=dict)   # model -> reported splits, in first-seen order
    applied: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    cleaned: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    dropped: list[dict] = field(default_factory=list)


def read_split_map(path: Path) -> dict[str, list[dict]]:
    mapped: dict[str, list[dict]] = defaultdict(list)
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            mapped[row["table_split"].strip()].append({
                "graph_split": row["graph_split"].strip(), "coverage": row["coverage"].strip(),
                "fallback": row["fallback"].strip() == "yes"})
    return mapped


def targets(table_split: str, split_map: dict[str, list[dict]], line: int) -> list[tuple[str, str]] | None:
    """(graph split, default coverage) pairs for a table split; None when the map drops the row."""
    entries = split_map.get(table_split)
    if entries is None:
        if table_split not in SPLITS:
            raise RecountError(f"models.csv line {line}: split {table_split!r} is not in split_map.csv and is not a split")
        return [(table_split, "full")]
    if any(entry["coverage"] == "none" for entry in entries):
        return None
    for fallback in (False, True):   # a fallback row applies only when the other targets are not splits
        found = [(e["graph_split"], e["coverage"]) for e in entries if e["fallback"] == fallback and e["graph_split"] in SPLITS]
        if found:
            return found
    raise RecountError(f"models.csv line {line}: split {table_split!r} maps to no split")


def read_claims(models_csv: Path, split_map: dict[str, list[dict]]) -> Claims:
    claims = Claims()
    with open(models_csv, encoding="utf-8", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            model, role, split = row["model"].strip(), row["role"].strip(), row["split"].strip()
            if role == "trained_on":
                mapped = targets(split, split_map, line)
                if mapped is None:
                    claims.dropped.append({"model": model, "table_split": split,
                                           "reason": DROP_REASONS.get(split, "not in the graph")})
                    continue
                for graph_split, default in mapped:
                    claims.edges.append(Edge(line, model, graph_split, row["status"].strip(),
                                             row["coverage"].strip() or default, row["exposure_type"].strip()))
            elif role == "reports":
                if split not in SPLITS:
                    raise RecountError(f"models.csv line {line}: reported split {split!r} is not a split")
                reported = claims.benchmarks.setdefault(model, [])
                if split not in reported:
                    reported.append(split)
            elif role == "applied":
                claims.applied[model].add(split)
            elif role == "cleaned_against":
                claims.cleaned[model].add(split)
    return claims


def read_sources(rows_dir: Path, splits: set[str]) -> tuple[dict[str, set[tuple[str, str]]], dict[str, list[tuple[str, str]]], dict[str, int]]:
    """Per split: the set of (family, source) it holds, its clips' sources in order, and its row count."""
    sources: dict[str, set[tuple[str, str]]] = defaultdict(set)
    clips: dict[str, list[tuple[str, str]]] = defaultdict(list)
    sizes: dict[str, int] = defaultdict(int)
    for dataset in sorted({SPLITS[split].dataset for split in splits}):
        path = rows_dir / f"{dataset}.csv"
        if not path.exists():
            continue
        with open(path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                split = row["split"]
                if split not in splits:
                    continue
                sizes[split] += 1
                key = (row["family"], row["source_id"])
                clips[split].append(key)
                if row["source_id"]:
                    sources[split].add(key)
    return sources, clips, sizes


def read_lists(rows_dir: Path) -> dict[str, set[tuple[str, str]]]:
    listed: dict[str, set[tuple[str, str]]] = defaultdict(set)
    path = rows_dir / "lists.csv"
    if path.exists():
        with open(path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                listed[row["list_name"]].add((row["family"], row["source_id"]))
    return listed


def recount(rows_dir: Path, models_csv: Path, split_map_csv: Path) -> dict:
    claims = read_claims(models_csv, read_split_map(split_map_csv))
    needed = {edge.graph_split for edge in claims.edges} | {b for reported in claims.benchmarks.values() for b in reported}
    sources, clips, sizes = read_sources(rows_dir, needed)
    lists = read_lists(rows_dir)

    def affected(benchmark: str, train_splits: set[str], skip: set[tuple[str, str]]) -> int:
        held = set().union(*(sources[split] for split in train_splits if split != benchmark)) - skip
        return sum(1 for key in clips[benchmark] if key[1] and key in held)

    per_edge, unions = [], []
    for model in sorted({edge.model for edge in claims.edges} | set(claims.benchmarks)):
        skip = set().union(*(lists[name] for name in claims.applied.get(model, set())))
        edges = [edge for edge in claims.edges if edge.model == model]
        low = {edge.graph_split for edge in edges if edge.status == "confirmed" and edge.coverage == "full"}
        high = {edge.graph_split for edge in edges}
        for benchmark in claims.benchmarks.get(model, []):
            for edge in edges:
                per_edge.append({"model": model, "benchmark": benchmark, "edge_id": edge.line,
                                 "train_split": edge.graph_split, "status": edge.status, "coverage": edge.coverage,
                                 "exposure_type": edge.exposure_type,
                                 "affected": affected(benchmark, {edge.graph_split}, skip)})
            unions.append({"model": model, "benchmark": benchmark, "low": affected(benchmark, low, skip),
                           "high": affected(benchmark, high, skip), "benchmark_size": sizes[benchmark],
                           "cleaned": benchmark in claims.cleaned.get(model, set())})
    per_edge.sort(key=lambda r: (r["model"], r["benchmark"], r["edge_id"], r["train_split"]))
    unions.sort(key=lambda r: (r["model"], r["benchmark"]))
    return {"generated_by": "oracle/model_unions.py", "rows_dir": rows_dir.as_posix(),
            "per_edge": per_edge, "unions": unions, "dropped": claims.dropped}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oracle.model_unions", description="Recount the model view from files.")
    parser.add_argument("--rows", type=Path, default=Path("build/rows"))
    parser.add_argument("--models", type=Path, default=REPO_ROOT / "models" / "models.csv")
    parser.add_argument("--split-map", type=Path, default=REPO_ROOT / "models" / "split_map.csv")
    parser.add_argument("--out", type=Path, default=Path("build/model_unions.json"))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    if not args.rows.is_dir():
        print(f"oracle.model_unions: {args.rows} is not a folder of row files", file=sys.stderr)
        return 1
    try:
        result = recount(args.rows, args.models, args.split_map)
    except RecountError as error:
        log_event(run_id, "oracle", "models_invalid", reason=str(error))
        print(f"oracle.model_unions: {error}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for drop in result["dropped"]:
        log_event(run_id, "oracle", "model_row_dropped", **drop)
    log_event(run_id, "oracle", "model_unions", out=str(args.out), rows_dir=result["rows_dir"],
              per_edge=len(result["per_edge"]), unions=len(result["unions"]), dropped=len(result["dropped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
