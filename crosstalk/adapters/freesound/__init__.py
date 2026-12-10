"""Lane A's registry of Freesound adapters, keyed by dataset. P0a created it empty and A3 fills it."""
from collections.abc import Callable, Iterator
from pathlib import Path

from crosstalk.adapters.freesound import clotho, esc50, fsd50k, urbansound8k, wavcaps_fs
from crosstalk.schema import CanonicalRow

ADAPTERS: dict[str, Callable[[Path, str], Iterator[CanonicalRow]]] = {
    "esc50": esc50.rows,
    "us8k": urbansound8k.rows,
    "fsd50k": fsd50k.rows,
    "clotho": clotho.rows,
    "wavcaps_fs": wavcaps_fs.rows,
}
