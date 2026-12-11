"""Tier 2, the uploader hop: query 04 and the class map it reads.

A tier 2 clip is a benchmark clip with no tier 1 match whose recording's uploader also uploaded a training clip of
the same class. It is a risk signal, not a shared recording. `class_map.csv` maps each ESC-50 and UrbanSound8K
class to the AudioSet MIDs FSD50K labels its clips with; a class with no MID never matches. The check and the page
export both run the hop through this module, so they count by one rule.
"""
import csv
import time
from pathlib import Path

from crosstalk.log import log_event
from crosstalk.store import REPO_ROOT, run_file

QUERY = REPO_ROOT / "queries" / "04-uploader-hop.cypher"
NO_UPLOADER_QUERY = REPO_ROOT / "queries" / "checks" / "tier2-no-uploader.cypher"
CLASS_MAP = REPO_ROOT / "class_map.csv"
CLASS_MAP_HEADER = ["dataset", "class", "audioset_mid", "audioset_name", "note"]
HOP_COLUMNS = ("eval_items_affected", "eval_recordings", "shared_uploaders")


def load_class_map(path: Path) -> list[dict]:
    """The rows of a class map that name a MID, as query 04's `$class_map`: `{dataset, class, mid}`."""
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header != CLASS_MAP_HEADER:
            raise ValueError(f"{Path(path).name}: the header must be {','.join(CLASS_MAP_HEADER)}")
        return [{"dataset": row[0], "class": row[1], "mid": row[2]} for row in reader if row and row[2]]


def uploader_hop(conn, class_map: list[dict], train: list[str], eval_split: str, run_id: str, stage: str) -> dict:
    """Query 04 for one benchmark split: how many of its clips tier 2 reaches, from how many recordings."""
    started = time.monotonic()
    (rows,) = run_file(conn, QUERY, {"class_map": class_map, "train": list(train), "eval": eval_split})
    counts = {column: int(dict(rows[0])[column] or 0) if rows else 0 for column in HOP_COLUMNS}
    log_event(run_id, stage, "query_done", query=QUERY.name, eval=eval_split, train=list(train), rows=len(rows),
              class_map_rows=len(class_map), eval_items_affected=counts["eval_items_affected"],
              seconds=round(time.monotonic() - started, 3))
    return counts


def no_uploader(conn, train: list[str], eval_split: str, run_id: str, stage: str) -> int:
    """How many clips of a benchmark split the hop cannot check: no tier 1 match and no usable uploader."""
    started = time.monotonic()
    (rows,) = run_file(conn, NO_UPLOADER_QUERY, {"train": list(train), "eval": eval_split})
    count = int(dict(rows[0])["eval_items_no_uploader"] or 0) if rows else 0
    log_event(run_id, stage, "query_done", query=f"checks/{NO_UPLOADER_QUERY.name}", eval=eval_split,
              train=list(train), rows=len(rows), eval_items_no_uploader=count,
              seconds=round(time.monotonic() - started, 3))
    return count
