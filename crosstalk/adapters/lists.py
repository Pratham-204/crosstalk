"""The four exclusion lists as list rows: WavCaps's three lists and DCASE 2024 Task 6's forbidden Freesound IDs.

A WavCaps list has a "FreeSound" array of sound IDs and an "AudioSet" array of names like "Y<11 characters>.wav".
Duplicates and the literal entry "Not found" are dropped and counted in the log.

    python -m crosstalk.adapters.lists --raw data/raw --out build/rows
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from crosstalk.log import log_event, new_run_id
from crosstalk.rows import write_list_rows
from crosstalk.schema import LISTS, ListRow, validate_list_row

WAVCAPS_LISTS = ("ub8k_esc50_vggsound", "all_ac", "test_ac")
_AUDIOSET_NAME = re.compile(r"Y(.{11})\.wav")


def _freesound_id(entry: object) -> tuple[str | None, str | None]:
    """(source ID, None) for a whole number, or (None, the reason it was dropped)."""
    text = str(entry).strip()
    if text.isdigit():
        return str(int(text)), None
    return None, "not_found" if text == "Not found" else "malformed"


def _youtube_id(entry: object) -> tuple[str | None, str | None]:
    match = _AUDIOSET_NAME.fullmatch(str(entry).strip())
    return (match.group(1), None) if match else (None, "malformed")


def _list_rows(list_name: str, entries: Iterable[tuple[str, object]], run_id: str) -> Iterator[ListRow]:
    """Yield one row per distinct (family, source) of `entries`, then log the list's counts."""
    owner = LISTS[list_name]
    seen: set[tuple[str, str]] = set()
    drops: Counter[str] = Counter()
    rows_in = 0
    out: Counter[str] = Counter()
    for family, entry in entries:
        rows_in += 1
        source, reason = _freesound_id(entry) if family == "freesound" else _youtube_id(entry)
        if source is None:
            drops[reason] += 1
            continue
        if (family, source) in seen:
            drops["duplicate"] += 1
            continue
        seen.add((family, source))
        row = ListRow(list_name, owner, family, source)
        validate_list_row(row)
        out[family] += 1
        yield row
    log_event(run_id, "adapter", "list_done", list_name=list_name, rows_in=rows_in, rows_out=sum(out.values()),
              freesound=out["freesound"], youtube=out["youtube"], drops=dict(drops))


def _wavcaps_entries(path: Path) -> Iterator[tuple[str, object]]:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    for entry in data.get("FreeSound", []):
        yield "freesound", entry
    for entry in data.get("AudioSet", []):
        yield "youtube", entry


def _dcase_entries(path: Path) -> Iterator[tuple[str, object]]:
    with open(path, encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            yield "freesound", record["sound_id"]


def rows(raw_dir: Path, run_id: str) -> Iterator[ListRow]:
    for name in WAVCAPS_LISTS:
        yield from _list_rows(name, _wavcaps_entries(raw_dir / "wavcaps" / f"blacklist_exclude_{name}.json"), run_id)
    dcase = raw_dir / "dcase2024" / "dcase2024_task6_excluded_freesound_ids.csv"
    yield from _list_rows("dcase2024", _dcase_entries(dcase), run_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.adapters.lists",
                                     description="Write the four exclusion lists as build/rows/lists.csv.")
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("build/rows"))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    written = write_list_rows(args.out / "lists.csv", rows(args.raw, run_id))
    log_event(run_id, "adapter", "file_written", dataset="lists", rows=written, file="lists.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
