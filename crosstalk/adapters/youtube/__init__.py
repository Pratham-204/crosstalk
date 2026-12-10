"""Lane B's registry of YouTube adapters, keyed by dataset. P0a creates it empty and B1 and B2 fill it."""
from collections.abc import Callable, Iterator
from pathlib import Path

from crosstalk.schema import CanonicalRow

ADAPTERS: dict[str, Callable[[Path, str], Iterator[CanonicalRow]]] = {}
