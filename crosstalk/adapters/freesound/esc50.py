"""ESC-50: one row per clip of esc50/esc50.csv. The uploader comes from the dataset's LICENSE file."""
import csv
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from crosstalk.adapters.freesound._common import Tally, clean_name, counted, sound_id
from crosstalk.pseudonym import uploader_key
from crosstalk.schema import CanonicalRow

# "- [1-100032-A.ogg]: clip derived from <file> (http://www.freesound.org/people/<user>/sounds/<id>/) by <user> [CC0]"
_LICENSE_LINE = re.compile(
    r"^- \[(\d+)-(\d+)-([A-Za-z]+)\.ogg\]:.*?\(https?://(?:www\.)?freesound\.org/people/([^/]+)/sounds/\d+/?\)"
)


def _uploaders(path: Path) -> dict[tuple[str, str, str], str]:
    """(fold, source ID, take) -> uploader name, from the LICENSE file's clip lines."""
    found = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            match = _LICENSE_LINE.match(line)
            if match:
                fold, source, take, user = match.groups()
                found[(fold, source, take)] = unquote(user)
    return found


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("esc50", run_id)
    uploaders = _uploaders(raw_dir / "esc50" / "esc50_LICENSE")
    with open(raw_dir / "esc50" / "esc50.csv", encoding="utf-8", newline="") as handle:
        for record in counted(csv.DictReader(handle), tally):
            source = sound_id(record["src_file"])
            if source is None:
                tally.drop("source_not_a_number")
                continue
            name = clean_name(uploaders.get((record["fold"].strip(), record["src_file"].strip(), record["take"].strip())))
            yield tally.emit(CanonicalRow(
                dataset="esc50", split="esc50", clip_id=record["filename"], family="freesound", source_id=source,
                start_s=None, label=record["category"], fold=int(record["fold"]), uploader_key=uploader_key(name),
            ))
    tally.done()
