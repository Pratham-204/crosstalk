"""AudioCaps: one row per (youtube_id, start_time) of audiocaps/{train,val,test}.csv. Captions are dropped.

Val and test list each clip five times, once per caption, so repeats of a clip are counted as notes, not drops.
"""
import csv
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.youtube._common import Tally, counted
from crosstalk.schema import CanonicalRow

FILES = {"audiocaps_train": "train.csv", "audiocaps_val": "val.csv", "audiocaps_test": "test.csv"}


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("audiocaps", run_id)
    for split, file in FILES.items():
        seen: set[str] = set()
        with open(raw_dir / "audiocaps" / file, encoding="utf-8", newline="") as handle:
            for record in counted(csv.DictReader(handle), tally):
                ytid, start = record["youtube_id"].strip(), record["start_time"].strip()
                if not ytid or not start.isdigit():
                    tally.drop("bad_ytid_or_start")
                    continue
                clip_id = f"{ytid}_{int(start)}"
                if clip_id in seen:
                    tally.note("extra_caption")
                    continue
                seen.add(clip_id)
                yield tally.emit(CanonicalRow(
                    dataset="audiocaps", split=split, clip_id=clip_id, family="youtube", source_id=ytid,
                    start_s=int(start), label="", fold=None, uploader_key="",
                ))
    tally.done()
