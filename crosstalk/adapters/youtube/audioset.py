"""AudioSet: one row per segment of the three v1 segment tables (eval, balanced train, unbalanced train)."""
from collections.abc import Iterator
from pathlib import Path

from crosstalk.adapters.youtube._common import AUDIOSET_TABLES, Tally, counted, segments
from crosstalk.schema import CanonicalRow


def rows(raw_dir: Path, run_id: str) -> Iterator[CanonicalRow]:
    tally = Tally("audioset", run_id)
    for split, file in AUDIOSET_TABLES.items():
        seen: set[str] = set()
        for segment in counted(segments(raw_dir / "audioset" / file), tally):
            if not segment.ytid:
                tally.drop("empty_ytid")
                continue
            clip_id = f"{segment.ytid}_{segment.start_s}"
            if clip_id in seen:  # none in the v1 tables (measured); schema.md says to agree a suffix rule if any appear
                tally.drop("duplicate_uid")
                continue
            seen.add(clip_id)
            yield tally.emit(CanonicalRow(
                dataset="audioset", split=split, clip_id=clip_id, family="youtube", source_id=segment.ytid,
                start_s=segment.start_s, label=segment.labels, fold=None, uploader_key="",
            ))
    tally.done()
