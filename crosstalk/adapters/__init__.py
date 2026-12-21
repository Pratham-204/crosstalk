"""Freesound and YouTube adapters, keyed by dataset."""
from crosstalk.adapters.freesound import ADAPTERS as FREESOUND_ADAPTERS
from crosstalk.adapters.youtube import ADAPTERS as YOUTUBE_ADAPTERS

ALL_ADAPTERS = {**FREESOUND_ADAPTERS, **YOUTUBE_ADAPTERS}
