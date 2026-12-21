"""YouTube adapters, keyed by dataset."""
from collections.abc import Callable, Iterator
from pathlib import Path

from crosstalk.adapters.youtube import audiocaps, audioset, vggsound, wavcaps_as
from crosstalk.schema import CanonicalRow

ADAPTERS: dict[str, Callable[[Path, str], Iterator[CanonicalRow]]] = {
    "audioset": audioset.rows,
    "vggsound": vggsound.rows,
    "audiocaps": audiocaps.rows,
    "wavcaps_as": wavcaps_as.rows,
}
