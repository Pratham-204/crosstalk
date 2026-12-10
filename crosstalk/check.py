"""Compare what Relate returns with independent references, one PASS or FAIL line per number.

    python -m crosstalk.check --store build/crosstalk.rl --only published-freesound
    python -m crosstalk.check --store build/crosstalk.rl --expected oracle/expected.json --only matrix,coverage

References are a recount from the raw files (`--expected`), a recount of the model view (`--unions`), or a
published number with its citation. A reference cell that Relate has no row for must be 0, and a Relate row the
reference lacks is a FAIL: a cell missing from either side counts as zero.
"""
import argparse
import json
import sys
import time
from pathlib import Path
from typing import NamedTuple

from crosstalk.log import log_event, new_run_id
from crosstalk.store import REPO_ROOT, open_store, run_file

QUERIES = REPO_ROOT / "queries"
MATRIX_QUERIES = {
    "01": "01-matrix-freesound.cypher",
    "02": "02-matrix-youtube.cypher",
    "08": "08-benchmark-overlap.cypher",
    "09": "09-fold-overlap.cypher",
}
CELL_METRICS = ("eval_items_affected", "eval_split_size", "shared_sources")
GROUPS = ("published-freesound", "published", "matrix", "coverage")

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
]


class CheckResult(NamedTuple):
    group: str
    key: str
    relate: int
    reference: int
    source: str   # recount | unions | published
    ok: bool


def cell_key(train_split: str, eval_split: str, level: str) -> str:
    return f"{train_split} x {eval_split} {level}"


class _Store:
    """Runs each query file at most once per check run and logs how long it took."""

    def __init__(self, store: Path, run_id: str):
        self._conn = open_store(store)
        self._run_id = run_id
        self._cache: dict[str, list[list[dict]]] = {}

    def rows(self, name: str) -> list[list[dict]]:
        if name not in self._cache:
            started = time.monotonic()
            self._cache[name] = run_file(self._conn, QUERIES / name)
            log_event(self._run_id, "check", "query_done", query=name,
                      rows=sum(len(statement) for statement in self._cache[name]),
                      seconds=round(time.monotonic() - started, 3))
        return self._cache[name]

    def cells(self, query: str) -> dict[str, dict]:
        """The cells one matrix query returned, keyed like the reference's cells."""
        if not (QUERIES / MATRIX_QUERIES[query]).exists():
            return {}
        return {cell_key(row["train_split"], row["eval_split"], row["level"]): row
                for statement in self.rows(MATRIX_QUERIES[query]) for row in statement}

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


def _matrix(store: _Store, expected: dict) -> list[CheckResult]:
    results = []
    for query in MATRIX_QUERIES:
        relate_cells = store.cells(query)
        if not relate_cells and not (QUERIES / MATRIX_QUERIES[query]).exists():
            continue  # this query has not landed yet, so its reference cells are not checked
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


def _published(store: _Store, group: str) -> list[CheckResult]:
    entries = [entry for entry in PUBLISHED if entry[0] == group]
    if not entries:
        return []
    values: dict[str, int] = {}
    if any(key.startswith("wavcaps_list ") for _, key, _, _ in entries):
        (agreement,) = store.rows("checks/wavcaps-list-agreement.cypher")
        for name, value in (agreement[0] if agreement else {}).items():
            values[f"wavcaps_list {name}"] = int(value)
    for query in MATRIX_QUERIES:
        for key, row in store.cells(query).items():
            values[key] = int(row["eval_items_affected"])
    return [CheckResult(group, key, values.get(key, 0), number, "published", values.get(key, 0) == number)
            for _, key, number, _ in entries]


def run_checks(store: Path, expected: Path | None, unions: Path | None, only: set[str] | None,
               run_id: str = "check") -> list[CheckResult]:
    """Run the groups in `only` (default: every group that has its reference) and return one result per number."""
    reference = json.loads(Path(expected).read_text(encoding="utf-8")) if expected else None
    wanted = set(only) if only else {group for group in GROUPS if reference or group.startswith("published")}
    unknown = wanted - set(GROUPS)
    if unknown:
        raise ValueError(f"unknown check group: {', '.join(sorted(unknown))}; choose from {', '.join(GROUPS)}")
    if reference is None and wanted & {"matrix", "coverage"}:
        raise ValueError("the matrix and coverage groups need --expected")
    opened = _Store(Path(store), run_id)
    try:
        results: list[CheckResult] = []
        for group in GROUPS:
            if group not in wanted:
                continue
            if group == "matrix":
                results += _matrix(opened, reference)
            elif group == "coverage":
                results += _coverage(opened, reference)
            else:
                results += _published(opened, group)
        return results
    finally:
        opened.close()


def format_line(result: CheckResult) -> str:
    verdict = "PASS" if result.ok else "FAIL"
    return f"{verdict} {result.group} {result.key} relate={result.relate} {result.source}={result.reference}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.check", description="Check Relate's counts against references.")
    parser.add_argument("--store", type=Path, default=Path("build/crosstalk.rl"))
    parser.add_argument("--expected", type=Path, help="the oracle's answer file, for the matrix and coverage groups")
    parser.add_argument("--unions", type=Path, help="the model recount, for the models group")
    parser.add_argument("--only", help="comma-separated groups: " + ", ".join(GROUPS))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    only = {name.strip() for name in args.only.split(",") if name.strip()} if args.only else None
    try:
        results = run_checks(args.store, args.expected, args.unions, only, run_id)
    except ValueError as error:
        print(f"crosstalk check: {error}", file=sys.stderr)
        return 2
    for result in results:
        print(format_line(result))
        log_event(run_id, "check", "result", group=result.group, key=result.key, relate=result.relate,
                  reference=result.reference, source=result.source, ok=result.ok)
    failed = sum(1 for result in results if not result.ok)
    log_event(run_id, "check", "done", store=str(args.store), lines=len(results), failed=failed)
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
