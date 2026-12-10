"""UrbanSound8K: one row per slice of soundata's index. Its metadata names no uploader."""
import json
import re
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.freesound._common import Tally, sound_id
from crosstalk.schema import CanonicalRow

# Class IDs 0 to 9, in the dataset's own order.
CLASSES = ["air_conditioner", "car_horn", "children_playing", "dog_bark", "drilling", "engine_idling", "gun_shot",
           "jackhammer", "siren", "street_music"]
_FOLD = re.compile(r"fold(\d+)/")


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("us8k", run_id)
    with open(raw_dir / "urbansound8k" / "urbansound8k_index_1.0.json", encoding="utf-8") as handle:
        clips = json.load(handle)["clips"]
    for key, entry in clips.items():
        tally.rows_in += 1
        parts = key.split("-")  # <fsID>-<classID>-<occurrenceID>-<sliceID>
        fold = _FOLD.search(entry["audio"][0])
        source = sound_id(parts[0])
        if len(parts) != 4 or source is None or not parts[1].isdigit() or int(parts[1]) >= len(CLASSES) or not fold:
            tally.drop("malformed_key")
            continue
        yield tally.emit(CanonicalRow(
            dataset="us8k", split="us8k", clip_id=key, family="freesound", source_id=source, start_s=None,
            label=CLASSES[int(parts[1])], fold=int(fold.group(1)), uploader_key="",
        ))
    tally.done()
