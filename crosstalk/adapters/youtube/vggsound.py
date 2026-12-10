"""VGGSound: one row per line of vggsound/vggsound.csv, which has no header: ytid, start, label, train|test."""
import csv
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.youtube._common import Tally, counted
from crosstalk.schema import CanonicalRow

SPLITS = {"train": "vggsound_train", "test": "vggsound_test"}


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("vggsound", run_id)
    seen: set[tuple[str, str]] = set()
    with open(raw_dir / "vggsound" / "vggsound.csv", encoding="utf-8", newline="") as handle:
        for record in counted(csv.reader(handle), tally):
            if len(record) != 4:
                tally.drop("not_four_columns")
                continue
            ytid, start, label, which = (field.strip() for field in record)
            split = SPLITS.get(which)
            if split is None:
                tally.drop("unknown_split")
                continue
            if not ytid or not start.isdigit():
                tally.drop("bad_ytid_or_start")
                continue
            clip_id = f"{ytid}_{int(start)}"
            if (split, clip_id) in seen:  # none in today's file (measured)
                tally.drop("duplicate_uid")
                continue
            seen.add((split, clip_id))
            yield tally.emit(CanonicalRow(
                dataset="vggsound", split=split, clip_id=clip_id, family="youtube", source_id=ytid,
                start_s=int(start), label=label, fold=None, uploader_key="",
            ))
    tally.done()
