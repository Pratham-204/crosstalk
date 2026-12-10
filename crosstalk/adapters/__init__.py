"""Every adapter, keyed by dataset. Each lane edits only its own registry; this module only merges the two."""
from crosstalk.adapters.freesound import ADAPTERS as FREESOUND_ADAPTERS
from crosstalk.adapters.youtube import ADAPTERS as YOUTUBE_ADAPTERS

ALL_ADAPTERS = {**FREESOUND_ADAPTERS, **YOUTUBE_ADAPTERS}
