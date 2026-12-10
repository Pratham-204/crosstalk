"""WavCaps AudioSet-SL: one row per entry of wavcaps/as_final.json. Captions are dropped.

An entry's `id` is "Y<ytid>.wav" and carries no start. The start is borrowed from the AudioSet segment tables when the
video appears there, and left empty otherwise, so window-level counts that use it are inferred (schema.md s6).
"""
import json
import re
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.youtube._common import Tally, audioset_starts
from crosstalk.schema import CanonicalRow

_NAME = re.compile(r"Y(.{11})\.wav")  # the same rule the exclusion-list adapter uses for WavCaps's AudioSet names


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("wavcaps_as", run_id)
    with open(raw_dir / "wavcaps" / "as_final.json", encoding="utf-8") as handle:
        entries = json.load(handle)["data"]
    kept: list[tuple[str, str]] = []
    seen: set[str] = set()
    for entry in entries:
        tally.rows_in += 1
        name = str(entry.get("id", "")).strip()
        match = _NAME.fullmatch(name)
        if match is None:
            tally.drop("malformed_id")
            continue
        if name in seen:
            tally.drop("duplicate_id")
            continue
        seen.add(name)
        kept.append((name, match.group(1)))
    starts = audioset_starts(raw_dir, {ytid for _, ytid in kept})
    for name, ytid in kept:
        start = starts.get(ytid)
        if start is None:
            tally.note("no_audioset_start")
        yield tally.emit(CanonicalRow(
            dataset="wavcaps_as", split="wavcaps_as", clip_id=name, family="youtube", source_id=ytid,
            start_s=start, label="", fold=None, uploader_key="",
        ))
    tally.done()
