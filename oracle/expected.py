"""Recount shared sources directly from raw inputs.

Freesound eval items are clips. YouTube eval items are distinct (video,
start) segments. Shared sources count distinct sound IDs or case-sensitive
video IDs. Denominators are the loaded split sizes, including rows with
no usable ID.
"""

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

from crosstalk.log import log_event, new_run_id
from crosstalk.schema import SPLITS

from oracle.load import Inputs, Videos, load


def freesound_hits(training: Counter[int], evaluation: Counter[int]) -> Counter[int]:
    return Counter({sid: evaluation[sid] for sid in training.keys() & evaluation.keys()})


def youtube_video_hits(training: Videos, evaluation: Videos) -> Counter[str]:
    return Counter({video: len(evaluation[video]) for video in training.keys() & evaluation.keys()})


def youtube_hits(training: Videos, evaluation: Videos) -> dict[str, Counter[str]]:
    """Match starts by floor and windows by a strictly less than 10 s gap.

    Missing starts participate at video level only. Each eval segment can
    contribute at most once at each level, even with multiple training hits.
    """
    video_hits = youtube_video_hits(training, evaluation)
    start_hits, window_hits = Counter(), Counter()
    for video in video_hits:
        starts = training[video] - {None}
        start_seconds = {math.floor(start) for start in starts}
        for start in evaluation[video] - {None}:
            if math.floor(start) in start_seconds:
                start_hits[video] += 1
            if any(abs(other - start) < 10 for other in starts):
                window_hits[video] += 1
    return {"video": video_hits, "start": start_hits, "window": window_hits}


def cell(query: str, train: str, evaluation: str, level: str, hits: Counter, size: int) -> dict:
    return {
        "query": query,
        "train_split": train,
        "eval_split": evaluation,
        "level": level,
        "eval_items_affected": hits.total(),
        "eval_split_size": size,
        "shared_sources": len(hits),
    }


def matrix_cells(data: Inputs) -> list[dict]:
    cells = []
    for train, training in SPLITS.items():
        for evaluation, benchmark in SPLITS.items():
            if train == evaluation or training.family != benchmark.family:
                continue
            queries = []
            if training.matrix_row and benchmark.matrix_col:
                queries.append("01" if training.family == "freesound" else "02")
            if training.role == benchmark.role == "benchmark":
                queries.append("08")
            if not queries:
                continue
            if training.family == "freesound":
                levels = {"sound_id": freesound_hits(data.fs[train], data.fs[evaluation])}
            else:
                levels = youtube_hits(data.yt[train], data.yt[evaluation])
            for query in queries:
                for level, hits in levels.items():
                    cells.append(cell(query, train, evaluation, level, hits, data.sizes[evaluation]))
    for split, folds in data.folds.items():
        hits = Counter({sid: data.fs[split][sid] for sid, seen in folds.items() if len(seen) > 1})
        cells.append(cell("09", f"{split} (other folds)", split, "sound_id", hits, data.sizes[split]))
    return sorted(cells, key=lambda row: (row["query"], row["train_split"], row["eval_split"], row["level"]))


def coverage_rows(data: Inputs) -> list[dict]:
    """Count affected items on each list and on the union of the WavCaps lists."""
    rows = []
    for list_family, train in (("freesound", "wavcaps_fs"), ("youtube", "wavcaps_as")):
        if list_family == "freesound":
            lists = {name: ids for name, ids in data.fs_lists.items() if name != "dcase2024"}
        else:
            lists = dict(data.yt_lists)
        lists["wavcaps_any"] = set().union(*lists.values())
        for evaluation, info in SPLITS.items():
            if not info.matrix_col or info.family != list_family:
                continue
            if list_family == "freesound":
                hits = freesound_hits(data.fs[train], data.fs[evaluation])
            else:
                hits = youtube_video_hits(data.yt[train], data.yt[evaluation])
            affected = hits.total()
            for name, source_ids in lists.items():
                rows.append({"list_name": name, "train_split": train, "eval_split": evaluation,
                             "eval_items_affected": affected,
                             "covered": sum(hits[source] for source in source_ids & hits.keys())})
    return sorted(rows, key=lambda row: (row["train_split"], row["eval_split"], row["list_name"]))


def dcase_rows(data: Inputs) -> list[dict]:
    rows = []
    for evaluation in ("clotho_eval", "fsd50k_eval"):
        clips = data.fs[evaluation]
        sources = clips.keys() & data.fs_lists["dcase2024"]
        rows.append({"list_name": "dcase2024", "eval_split": evaluation,
                     "eval_items": sum(clips[sid] for sid in sources), "sources": len(sources)})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.out.resolve().is_relative_to(args.raw.resolve()):
        parser.error("--out must be outside --raw")

    run_id = new_run_id()
    data = load(args.raw, run_id)
    cells = matrix_cells(data)
    coverage = coverage_rows(data)
    on_list = dcase_rows(data)
    result = {
        "generated_by": "oracle/expected.py",
        "raw_sha256": data.raw_sha256,
        "split_sizes": {split: data.sizes[split] for split in SPLITS},
        "cells": cells,
        "coverage": coverage,
        "on_list": on_list,
    }
    temporary = None
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=args.out.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write((json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        temporary.replace(args.out)
    except OSError as exc:
        log_event(run_id, "oracle", "write_failed", error=type(exc).__name__)
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    log_event(run_id, "oracle", "written", cells_by_query=Counter(row["query"] for row in cells),
              coverage=len(coverage), on_list=len(on_list))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
