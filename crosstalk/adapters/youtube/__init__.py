"""Lane B's registry of YouTube adapters, keyed by dataset. B1 adds AudioSet and VGGSound, B2 AudioCaps and WavCaps AS."""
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
