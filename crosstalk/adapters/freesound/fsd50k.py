"""FSD50K: dev.csv rows go to fsd50k_train or fsd50k_val by its split column, eval.csv rows to fsd50k_eval.

The label is the row's AudioSet MIDs, comma-separated, because the class map matches on MIDs.
"""
import csv
import json
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.freesound._common import Tally, clean_name, counted, sound_id
from crosstalk.pseudonym import uploader_key
from crosstalk.schema import CanonicalRow

_DEV_SPLITS = {"train": "fsd50k_train", "val": "fsd50k_val"}


def _uploaders(path: Path) -> dict[str, str]:
    with open(path, encoding="utf-8") as handle:
        return {clip: clean_name(info.get("uploader")) for clip, info in json.load(handle).items()}


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("fsd50k", run_id)
    unz = raw_dir / "fsd50k" / "unz"
    for part in ("dev", "eval"):
        uploaders = _uploaders(unz / "FSD50K.metadata" / f"{part}_clips_info_FSD50K.json")
        with open(unz / "FSD50K.ground_truth" / f"{part}.csv", encoding="utf-8", newline="") as handle:
            for record in counted(csv.DictReader(handle), tally):
                source = sound_id(record["fname"])
                split = "fsd50k_eval" if part == "eval" else _DEV_SPLITS.get(record["split"].strip())
                if source is None:
                    tally.drop("source_not_a_number")
                    continue
                if split is None:
                    tally.drop("unknown_dev_split")
                    continue
                yield tally.emit(CanonicalRow(
                    dataset="fsd50k", split=split, clip_id=record["fname"].strip(), family="freesound",
                    source_id=source, start_s=None, label=record["mids"].strip(), fold=None,
                    uploader_key=uploader_key(uploaders.get(record["fname"].strip(), "")),
                ))
    tally.done()
