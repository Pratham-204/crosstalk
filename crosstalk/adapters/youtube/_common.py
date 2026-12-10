"""Shared by the YouTube adapters: the AudioSet segment tables, which B1 turns into rows and B2 reads for starts.

Counting and logging reuse lane A's Tally, so both lanes write the same "done" log line.
"""
import csv
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from crosstalk.adapters.freesound._common import Tally, counted

__all__ = ["AUDIOSET_TABLES", "Segment", "Tally", "counted", "segments", "audioset_starts"]

# split -> file under data/raw/audioset/
AUDIOSET_TABLES = {
    "audioset_eval": "eval_segments.csv",
    "audioset_balanced": "balanced_train_segments.csv",
    "audioset_unbalanced": "unbalanced_train_segments.csv",
}


class Segment(NamedTuple):
    ytid: str
    start_s: int          # int(start_seconds): 72 of the 2,084,320 segments start on a fraction of a second
    labels: str           # positive_labels, comma-separated AudioSet MIDs


def segments(path: Path) -> Iterator[Segment]:
    """One Segment per data line of an AudioSet segment table. The three "#" header lines are skipped."""
    with open(path, encoding="utf-8", newline="") as handle:
        for record in csv.reader(handle, skipinitialspace=True):
            if not record or record[0].startswith("#"):
                continue
            ytid, start, _end, labels = record
            yield Segment(ytid.strip(), int(float(start)), labels.strip())


def audioset_starts(raw_dir: Path, wanted: set[str]) -> dict[str, int]:
    """ytid -> start for each video in `wanted` that an AudioSet table lists. No video sits in two tables (measured)."""
    found: dict[str, int] = {}
    for file in AUDIOSET_TABLES.values():
        for segment in segments(raw_dir / "audioset" / file):
            if segment.ytid in wanted:
                found.setdefault(segment.ytid, segment.start_s)
    return found
