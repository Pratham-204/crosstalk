"""Compare what Relate returns with independent references, one PASS or FAIL line per number.

    python -m crosstalk.check --store build/crosstalk.rl --only published-freesound
    python -m crosstalk.check --store build/crosstalk.rl --expected oracle/expected.json --only matrix,coverage
    python -m crosstalk.check --store build/crosstalk.rl --unions oracle/model_unions.json --only models,published
    python -m crosstalk.check --store data/crosstalk.rl --only tier2

Without --store it reads data/crosstalk.rl, as every crosstalk command that reads a store does, and a store that
does not exist is one line on stderr and exit 1.

References are a recount from the raw files (`--expected`), a recount of the model view (`--unions`), a
published number with its citation, or, for tier 2, a count measured in recon with plain Python. A reference cell that Relate has no row for must be 0, and a Relate row the
reference lacks is a FAIL: a cell missing from either side counts as zero.

The models group prints one line per training edge and reported benchmark, then the low and high of each model
and benchmark. A row both sides have must also agree on the fields beside its counts; each one that differs is
one more FAIL line.

The tier2 group runs query 04 with `class_map.csv` (`--class-map`) for each benchmark in TIER2 and prints one line
per benchmark for its clips, and one more FAIL line when the recordings differ.
"""
import argparse
import json
import sys
import time
from pathlib import Path
from typing import NamedTuple

from crosstalk.cli import DEFAULT_STORE, _store_or_exit
from crosstalk.log import log_event, new_run_id
from crosstalk.store import REPO_ROOT, open_store, run_file
from crosstalk.tier2 import CLASS_MAP, load_class_map, uploader_hop

QUERIES = REPO_ROOT / "queries"
MATRIX_QUERIES = {
    "01": "01-matrix-freesound.cypher",
    "02": "02-matrix-youtube.cypher",
    "08": "08-benchmark-overlap.cypher",
    "09": "09-fold-overlap.cypher",
}
CELL_METRICS = ("eval_items_affected", "eval_split_size", "shared_sources")
MODEL_QUERY = "06-model-exposure.cypher"
EDGE_FIELDS = ("status", "coverage", "exposure_type")
UNION_FIELDS = ("benchmark_size", "cleaned")
GROUPS = ("published-freesound", "published", "tier2", "matrix", "coverage", "models")

_LAION = "LAION-CLAP online appendix, Table 4 (https://retrocirce.github.io/appendix/)"
_WAVCAPS_LIST = "WavCaps, blacklist_exclude_ub8k_esc50_vggsound.json: 2,219 FreeSound entries"

# (group, key, number, citation). The key names the Relate value the number is compared with.
PUBLISHED: list[tuple[str, str, int, str]] = [
    ("published-freesound", "wavcaps_list listed", 2219, _WAVCAPS_LIST),
    ("published-freesound", "wavcaps_list derived", 2219, _WAVCAPS_LIST),
    ("published-freesound", "wavcaps_list both", 2219, _WAVCAPS_LIST),
    ("published-freesound", "fsd50k_train x esc50 sound_id", 399, _LAION),
    ("published-freesound", "fsd50k_val x esc50 sound_id", 60, _LAION),
    ("published-freesound", "fsd50k_eval x esc50 sound_id", 171, _LAION),
    ("published-freesound", "fsd50k_train x us8k sound_id", 697, _LAION),
    ("published-freesound", "fsd50k_val x us8k sound_id", 180, _LAION),
    ("published-freesound", "fsd50k_eval x us8k sound_id", 341, _LAION),
    ("published-freesound", "fsd50k_train x clotho_eval sound_id", 54, _LAION),
    ("published-freesound", "fsd50k_val x clotho_eval sound_id", 15, _LAION),
    ("published-freesound", "fsd50k_eval x clotho_eval sound_id", 33, _LAION),
    ("published", "wavcaps_as x audiocaps_test video", 173, "Omni-Embed-Audio, Appendix B"),
    # The model gate's anchors. Pengi trains on FSD50K, so query 06 must give its edge to fsd50k_train the
    # count Table 4 prints for that training split.
    ("published", "pengi fsd50k_train x esc50", 399, _LAION),
    ("published", "pengi fsd50k_train x us8k", 697, _LAION),
]

# Tier 2, the uploader hop (query 04) against FSD50K dev, which is these two splits. No paper prints these
# numbers: they were measured in recon with plain Python, with no graph, so their lines say recon.
TIER2_TRAIN = ("fsd50k_train", "fsd50k_val")
_RECON = ("measured in recon with plain Python (overlap-oracle, scripts/hop.py), not from a paper; "
          "design s7 quotes the numbers")
# (benchmark split, clips, recordings, where the numbers come from)
TIER2: list[tuple[str, int, int, str]] = [
    ("esc50", 283, 189, _RECON),
    ("us8k", 1356, 196, _RECON),
]
TIER2_METRICS = ("eval_items_affected", "eval_recordings")


class CheckResult(NamedTuple):
    group: str
    key: str
    relate: int | str | bool
    reference: int | str | bool
    source: str   # recount | unions | published | recon
    ok: bool


def cell_key(train_split: str, eval_split: str, level: str) -> str:
    return f"{train_split} x {eval_split} {level}"


class _Store:
    """Runs each query file at most once per check run and logs how long it took."""

    def __init__(self, store: Path, run_id: str, class_map: Path = CLASS_MAP):
        self._conn = open_store(store)
        self._run_id = run_id
        self._class_map = Path(class_map)
        self._cache: dict[tuple, list[list[dict]]] = {}

    def rows(self, name: str, params: dict | None = None) -> list[list[dict]]:
        key = (name, *sorted((params or {}).items()))
        if key not in self._cache:
            started = time.monotonic()
            self._cache[key] = run_file(self._conn, QUERIES / name, params)
            log_event(self._run_id, "check", "query_done", query=name,
                      rows=sum(len(statement) for statement in self._cache[key]),
                      seconds=round(time.monotonic() - started, 3))
        return self._cache[key]

    def model_view(self) -> list[list[dict]]:
        """Query 06 for every model: per-edge rows, then one row per model and benchmark."""
        return self.rows(MODEL_QUERY, {"model": None})

    def cells(self, query: str) -> dict[str, dict]:
        """The cells one matrix query returned, keyed like the reference's cells."""
        return {cell_key(row["train_split"], row["eval_split"], row["level"]): row
                for statement in self.rows(MATRIX_QUERIES[query]) for row in statement}

    def tier2(self, eval_split: str) -> dict:
        """Query 04 for one benchmark against TIER2_TRAIN, with the class map. Logs how long it took."""
        return uploader_hop(self._conn, load_class_map(self._class_map), list(TIER2_TRAIN), eval_split,
                            self._run_id, "check")

    def close(self) -> None:
        self._conn.close()


def _compare(group: str, key: str, relate_row: dict | None, reference_row: dict | None, metrics: tuple[str, ...],
             source: str) -> list[CheckResult]:
    """One line for the first metric, and one more for each other metric that differs."""
    results = []
    for position, metric in enumerate(metrics):
        got = int((relate_row or {}).get(metric) or 0)
        want = int((reference_row or {}).get(metric) or 0)
        if position == 0:
            results.append(CheckResult(group, key, got, want, source, got == want))
        elif got != want and relate_row is not None and reference_row is not None:
            results.append(CheckResult(group, f"{key} {metric}", got, want, source, False))
    return results


def _fields(group: str, key: str, relate_row: dict | None, reference_row: dict | None, fields: tuple[str, ...],
            source: str) -> list[CheckResult]:
    """One FAIL line for each field that differs, when both sides have the row."""
    if relate_row is None or reference_row is None:
        return []
    return [CheckResult(group, f"{key} {field}", relate_row.get(field), reference_row.get(field), source, False)
            for field in fields if relate_row.get(field) != reference_row.get(field)]


def _matrix(store: _Store, expected: dict) -> list[CheckResult]:
    results = []
    for query in MATRIX_QUERIES:
        relate_cells = store.cells(query)
        reference = {cell_key(c["train_split"], c["eval_split"], c["level"]): c
                     for c in expected.get("cells", []) if c["query"] == query}
        for key in sorted(set(reference) | set(relate_cells)):
            results += _compare("matrix", key, relate_cells.get(key), reference.get(key), CELL_METRICS, "recount")
    return results


def _coverage(store: _Store, expected: dict) -> list[CheckResult]:
    coverage, on_list = store.rows("05-exclusion-coverage.cypher")
    results = []
    key_of = lambda r: f"{r['list_name']} {r['train_split']} x {r['eval_split']}"  # noqa: E731
    relate_rows = {key_of(r): r for r in coverage}
    reference = {key_of(r): r for r in expected.get("coverage", [])}
    for key in sorted(set(reference) | set(relate_rows)):
        results += _compare("coverage", key, relate_rows.get(key), reference.get(key),
                            ("covered", "eval_items_affected"), "recount")
    list_key = lambda r: f"{r['list_name']} on {r['eval_split']}"  # noqa: E731
    relate_rows = {list_key(r): r for r in on_list}
    reference = {list_key(r): r for r in expected.get("on_list", [])}
    for key in sorted(set(reference) | set(relate_rows)):
        results += _compare("coverage", key, relate_rows.get(key), reference.get(key), ("eval_items", "sources"),
                            "recount")
    return results


def _models(store: _Store, unions: dict) -> list[CheckResult]:
    per_edge, pairs = store.model_view()[:2]
    results = []
    edge_key = lambda r: (r["model"], r["benchmark"], r["edge_id"], r["train_split"])  # noqa: E731
    relate_rows = {edge_key(r): r for r in per_edge}
    reference = {edge_key(r): r for r in unions.get("per_edge", [])}
    for key in sorted(set(reference) | set(relate_rows)):
        model, benchmark, edge_id, train_split = key
        name = f"{model} {train_split} x {benchmark} edge {edge_id}"
        got, want = relate_rows.get(key), reference.get(key)
        results += _compare("models", name, got, want, ("affected",), "unions")
        results += _fields("models", name, got, want, EDGE_FIELDS, "unions")
    pair_key = lambda r: (r["model"], r["benchmark"])  # noqa: E731
    relate_rows = {pair_key(r): r for r in pairs}
    reference = {pair_key(r): r for r in unions.get("unions", [])}
    for key in sorted(set(reference) | set(relate_rows)):
        name = f"{key[0]} x {key[1]}"
        got, want = relate_rows.get(key), reference.get(key)
        results += _compare("models", f"{name} low", got, want, ("low",), "unions")
        results += _compare("models", f"{name} high", got, want, ("high",), "unions")
        results += _fields("models", name, got, want, UNION_FIELDS, "unions")
    return results


def _published(store: _Store, group: str) -> list[CheckResult]:
    entries = [entry for entry in PUBLISHED if entry[0] == group]
    if not entries:
        return []
    values: dict[str, int] = {}
    if any(key.startswith("wavcaps_list ") for _, key, _, _ in entries):
        (agreement,) = store.rows("checks/wavcaps-list-agreement.cypher")
        for name, value in (agreement[0] if agreement else {}).items():
            values[f"wavcaps_list {name}"] = int(value)
    if any(key.startswith("pengi ") for _, key, _, _ in entries):
        for row in store.model_view()[0]:
            values[f"{row['model'].lower()} {row['train_split']} x {row['benchmark']}"] = int(row["affected"])
    for query in MATRIX_QUERIES:
        for key, row in store.cells(query).items():
            values[key] = int(row["eval_items_affected"])
    return [CheckResult(group, key, values.get(key, 0), number, "published", values.get(key, 0) == number)
            for _, key, number, _ in entries]


def _tier2(store: _Store) -> list[CheckResult]:
    results = []
    for eval_split, clips, recordings, _ in TIER2:
        reference = {"eval_items_affected": clips, "eval_recordings": recordings}
        results += _compare("tier2", f"{'+'.join(TIER2_TRAIN)} x {eval_split}", store.tier2(eval_split), reference,
                            TIER2_METRICS, "recon")
    return results


def run_checks(store: Path, expected: Path | None, unions: Path | None, only: set[str] | None,
               run_id: str = "check", class_map: Path = CLASS_MAP) -> list[CheckResult]:
    """Run the groups in `only` (default: every group that has its reference) and return one result per number."""
    reference = json.loads(Path(expected).read_text(encoding="utf-8")) if expected else None
    model_reference = json.loads(Path(unions).read_text(encoding="utf-8")) if unions else None
    wanted = set(only) if only else {
        group for group in GROUPS
        if group.startswith("published") or group == "tier2" or (model_reference if group == "models" else reference)}
    unknown = wanted - set(GROUPS)
    if unknown:
        raise ValueError(f"unknown check group: {', '.join(sorted(unknown))}; choose from {', '.join(GROUPS)}")
    if reference is None and wanted & {"matrix", "coverage"}:
        raise ValueError("the matrix and coverage groups need --expected")
    if model_reference is None and "models" in wanted:
        raise ValueError("the models group needs --unions")
    if "tier2" in wanted and not Path(class_map).is_file():
        raise ValueError(f"the tier2 group needs its class map, and {Path(class_map).name} does not exist; "
                         "name it with --class-map")
    opened = _Store(Path(store), run_id, class_map)
    try:
        results: list[CheckResult] = []
        for group in GROUPS:
            if group not in wanted:
                continue
            if group == "matrix":
                results += _matrix(opened, reference)
            elif group == "coverage":
                results += _coverage(opened, reference)
            elif group == "models":
                results += _models(opened, model_reference)
            elif group == "tier2":
                results += _tier2(opened)
            else:
                results += _published(opened, group)
        return results
    finally:
        opened.close()


def format_line(result: CheckResult) -> str:
    verdict = "PASS" if result.ok else "FAIL"
    return f"{verdict} {result.group} {result.key} relate={result.relate} {result.source}={result.reference}"


def print_results(results: list[CheckResult], run_id: str, store: Path) -> int:
    """Print one line per number and the summary line. Returns how many lines failed."""
    for result in results:
        print(format_line(result))
        log_event(run_id, "check", "result", group=result.group, key=result.key, relate=result.relate,
                  reference=result.reference, source=result.source, ok=result.ok)
    failed = sum(1 for result in results if not result.ok)
    log_event(run_id, "check", "done", store=str(store), lines=len(results), failed=failed)
    print(f"{len(results) - failed} passed, {failed} failed")
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.check", description="Check Relate's counts against references.")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE,
                        help=f"the store (default {DEFAULT_STORE}, as every crosstalk command that reads one)")
    parser.add_argument("--expected", type=Path, help="the oracle's answer file, for the matrix and coverage groups")
    parser.add_argument("--unions", type=Path, help="the model recount, for the models group")
    parser.add_argument("--class-map", type=Path, default=CLASS_MAP,
                        help="the class map for the tier2 group (default: class_map.csv in the repository)")
    parser.add_argument("--only", help="comma-separated groups: " + ", ".join(GROUPS))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    only = {name.strip() for name in args.only.split(",") if name.strip()} if args.only else None
    store = _store_or_exit(args.store, "check")   # a missing store is one line on stderr, as for the other commands
    if store is None:
        log_event(run_id, "check", "store_missing", store=str(args.store))
        return 1
    try:
        results = run_checks(store, args.expected, args.unions, only, run_id, args.class_map)
    except ValueError as error:
        print(f"crosstalk check: {error}", file=sys.stderr)
        return 2
    return 1 if print_results(results, run_id, store) else 0


if __name__ == "__main__":
    sys.exit(main())
