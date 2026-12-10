"""WavCaps FreeSound: one row per entry of wavcaps/fsd_final.json. Captions, descriptions and tags are dropped.

The file is 147 MB, so entries are decoded one at a time instead of building the whole list.
"""
import json
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.freesound._common import Tally, clean_name, sound_id
from crosstalk.pseudonym import uploader_key
from crosstalk.schema import CanonicalRow

_BETWEEN_ENTRIES = " \t\r\n,"


def _entries(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    decoder = json.JSONDecoder()
    position = text.index("[", text.index('"data"')) + 1
    while True:
        while text[position] in _BETWEEN_ENTRIES:
            position += 1
        if text[position] == "]":
            return
        entry, position = decoder.raw_decode(text, position)
        yield entry


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("wavcaps_fs", run_id)
    seen = set()
    for entry in _entries(raw_dir / "wavcaps" / "fsd_final.json"):
        tally.rows_in += 1
        source = sound_id(str(entry.get("id", "")))
        if source is None:
            tally.drop("id_not_a_number")
            continue
        if source in seen:
            tally.drop("duplicate_id")
            continue
        seen.add(source)
        yield tally.emit(CanonicalRow(
            dataset="wavcaps_fs", split="wavcaps_fs", clip_id=source, family="freesound", source_id=source,
            start_s=None, label="", fold=None, uploader_key=uploader_key(clean_name(entry.get("author"))),
        ))
    tally.done()
