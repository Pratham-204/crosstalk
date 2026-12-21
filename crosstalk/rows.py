"""Canonical rows on disk: one UTF-8 CSV per dataset whose header is exactly the field names.

An empty cell means `None` for `start_s` and `fold`. Every adapter uses this writer. The recounts in
`oracle/` read the CSV files independently.
"""
import csv
from collections.abc import Iterable
from pathlib import Path

from crosstalk.schema import CanonicalRow, ListRow


def write_rows(path: Path, rows: Iterable[CanonicalRow]) -> int:
    """Write `rows` to `path` and return how many were written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CanonicalRow._fields)
        for row in rows:
            writer.writerow("" if value is None else value for value in row)
            written += 1
    return written


def write_list_rows(path: Path, rows: Iterable[ListRow]) -> int:
    """Write exclusion-list rows to `path` (build/rows/lists.csv) and return how many were written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(ListRow._fields)
        for row in rows:
            writer.writerow(row)
            written += 1
    return written
