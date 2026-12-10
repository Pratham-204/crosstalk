"""Shared by the five Freesound adapters: source-ID cleaning and the per-adapter log line."""
from collections import Counter
from collections.abc import Iterator

from crosstalk.log import log_event
from crosstalk.schema import CanonicalRow, validate_row


def sound_id(text: str | None) -> str | None:
    """A Freesound sound ID as decimal text, or None when the text is not a whole number."""
    cleaned = (text or "").strip()
    return str(int(cleaned)) if cleaned.isdigit() else None


def clean_name(name: str | None) -> str:
    return (name or "").strip()


class Tally:
    """Counts rows in, rows out and drops by reason for one adapter run, then logs them once."""

    def __init__(self, dataset: str, run_id: str):
        self.dataset, self.run_id = dataset, run_id
        self.rows_in = self.rows_out = self.with_uploader = 0
        self.drops: Counter[str] = Counter()
        self.notes: Counter[str] = Counter()

    def drop(self, reason: str) -> None:
        self.drops[reason] += 1

    def note(self, what: str) -> None:
        """Count something worth seeing in the log that is not a dropped row."""
        self.notes[what] += 1

    def emit(self, row: CanonicalRow) -> CanonicalRow:
        validate_row(row)
        self.rows_out += 1
        self.with_uploader += bool(row.uploader_key)
        return row

    def done(self) -> None:
        log_event(self.run_id, "adapter", "done", dataset=self.dataset, rows_in=self.rows_in,
                  rows_out=self.rows_out, with_uploader=self.with_uploader, drops=dict(self.drops), notes=dict(self.notes))


def counted(reader: Iterator[dict], tally: Tally) -> Iterator[dict]:
    for record in reader:
        tally.rows_in += 1
        yield record
