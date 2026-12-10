"""Clotho v2.1: one row per clip of the three metadata files. Captions and keywords never enter a row.

A sound_id of "Not found" keeps its row with an empty source_id, so split sizes stay right.
Development and validation are latin-1 files; evaluation is UTF-8.
"""
import csv
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.freesound._common import Tally, clean_name, counted, sound_id
from crosstalk.pseudonym import uploader_key
from crosstalk.schema import CanonicalRow

_FILES = (
    ("clotho_dev", "development", "latin-1"),
    ("clotho_val", "validation", "latin-1"),
    ("clotho_eval", "evaluation", "utf-8"),
)


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("clotho", run_id)
    for split, name, encoding in _FILES:
        path = raw_dir / "clotho" / f"clotho_metadata_{name}.csv"
        with open(path, encoding=encoding, newline="") as handle:
            for record in counted(csv.DictReader(handle), tally):
                text = (record["sound_id"] or "").strip()
                source = sound_id(text)
                if source is None and text != "Not found":
                    tally.drop("source_not_a_number")
                    continue
                if source is None:
                    tally.note("kept_without_source")
                yield tally.emit(CanonicalRow(
                    dataset="clotho", split=split, clip_id=record["file_name"], family="freesound",
                    source_id=source or "", start_s=None, label="", fold=None,
                    uploader_key=uploader_key(clean_name(record["manufacturer"])) if source else "",
                ))
    tally.done()
