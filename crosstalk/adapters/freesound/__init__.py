"""Lane A's registry of Freesound adapters, keyed by dataset. P0a creates it empty and A3 fills it."""
from collections.abc import Callable, Iterator
from pathlib import Path

from crosstalk.schema import CanonicalRow

ADAPTERS: dict[str, Callable[[Path, str], Iterator[CanonicalRow]]] = {}
