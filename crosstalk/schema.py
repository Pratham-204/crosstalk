"""The contract between the lanes: canonical rows, list rows, and the 18 splits.

Every adapter writes `CanonicalRow`s, the build and both recounts read them, and nothing else defines a split.
The matrix_row and matrix_col flags decide which pairs queries 01 and 02 and the oracle compute, so Relate and
the recount cannot disagree on which pairs exist.
"""
import re
from typing import NamedTuple


class CanonicalRow(NamedTuple):
    dataset: str          # a dataset name from the split table
    split: str            # a key of SPLITS
    clip_id: str          # the dataset's own row key
    family: str           # "freesound" | "youtube"
    source_id: str        # Freesound sound ID as decimal text, or a YouTube ID; "" only for Clotho's "Not found"
    start_s: int | None   # integer seconds; None for Freesound rows and for unknown YouTube starts
    label: str            # the dataset's class field; "" for the datasets in NO_LABEL_DATASETS
    fold: int | None      # ESC-50 1..5, UrbanSound8K 1..10, otherwise None
    uploader_key: str     # 12 lowercase hex characters, or ""


class ListRow(NamedTuple):
    list_name: str        # a key of LISTS
    owner: str            # LISTS[list_name]
    family: str           # "freesound" | "youtube"
    source_id: str        # Freesound ID, or the YouTube ID with WavCaps's "Y" prefix and ".wav" removed


class SplitInfo(NamedTuple):
    dataset: str
    family: str
    role: str             # "training" | "validation" | "benchmark"
    matrix_row: bool      # a row of the 01 and 02 matrices
    matrix_col: bool      # a column of the 01 and 02 matrices


class SchemaError(ValueError):
    """A row breaks the contract. The message names the field."""


FAMILIES = ("freesound", "youtube")

SPLITS: dict[str, SplitInfo] = {
    "esc50": SplitInfo("esc50", "freesound", "benchmark", False, True),
    "us8k": SplitInfo("us8k", "freesound", "benchmark", False, True),
    "fsd50k_train": SplitInfo("fsd50k", "freesound", "training", True, False),
    "fsd50k_val": SplitInfo("fsd50k", "freesound", "validation", True, False),
    "fsd50k_eval": SplitInfo("fsd50k", "freesound", "benchmark", False, True),
    "clotho_dev": SplitInfo("clotho", "freesound", "training", True, False),
    "clotho_val": SplitInfo("clotho", "freesound", "validation", True, True),
    "clotho_eval": SplitInfo("clotho", "freesound", "benchmark", False, True),
    "wavcaps_fs": SplitInfo("wavcaps_fs", "freesound", "training", True, False),
    "wavcaps_as": SplitInfo("wavcaps_as", "youtube", "training", True, False),
    "audiocaps_train": SplitInfo("audiocaps", "youtube", "training", True, False),
    "audiocaps_val": SplitInfo("audiocaps", "youtube", "validation", False, True),
    "audiocaps_test": SplitInfo("audiocaps", "youtube", "benchmark", False, True),
    "audioset_balanced": SplitInfo("audioset", "youtube", "training", True, False),
    "audioset_unbalanced": SplitInfo("audioset", "youtube", "training", True, False),
    "audioset_eval": SplitInfo("audioset", "youtube", "benchmark", False, True),
    "vggsound_train": SplitInfo("vggsound", "youtube", "training", True, False),
    "vggsound_test": SplitInfo("vggsound", "youtube", "benchmark", False, True),
}

LISTS: dict[str, str] = {
    "ub8k_esc50_vggsound": "WavCaps",
    "all_ac": "WavCaps",
    "test_ac": "WavCaps",
    "dcase2024": "DCASE 2024",
}

# Captions, descriptions and tags never enter a row, so these datasets carry no label at all.
NO_LABEL_DATASETS = {"wavcaps_fs", "wavcaps_as", "audiocaps", "clotho"}

# Clotho marks 19 clips "Not found"; they keep their rows and have no recording.
EMPTY_SOURCE_DATASETS = {"clotho"}

FOLD_RANGES = {"esc50": range(1, 6), "us8k": range(1, 11)}

_UPLOADER_KEY = re.compile(r"[0-9a-f]{12}")


def uid(split: str, clip_id: str) -> str:
    """The store-wide clip key, for example "esc50:1-100032-A-0.wav"."""
    return f"{split}:{clip_id}"


def validate_row(row: CanonicalRow) -> None:
    """Raise SchemaError naming the first field of `row` that breaks the contract."""
    info = SPLITS.get(row.split)
    if info is None:
        raise SchemaError(f"split: {row.split!r} is not one of the {len(SPLITS)} splits")
    if row.dataset != info.dataset:
        raise SchemaError(f"dataset: {row.dataset!r} does not own split {row.split!r} ({info.dataset!r} does)")
    if row.family != info.family:
        raise SchemaError(f"family: {row.family!r} on split {row.split!r}, which is {info.family!r}")
    if not row.clip_id:
        raise SchemaError(f"clip_id: empty on split {row.split!r}")
    if not row.source_id and row.dataset not in EMPTY_SOURCE_DATASETS:
        raise SchemaError(f"source_id: empty on {uid(row.split, row.clip_id)}; only Clotho rows may have none")
    if row.start_s is not None:
        if row.family == "freesound":
            raise SchemaError(f"start_s: {row.start_s!r} on Freesound row {uid(row.split, row.clip_id)}; must be None")
        if isinstance(row.start_s, bool) or not isinstance(row.start_s, int) or row.start_s < 0:
            raise SchemaError(f"start_s: {row.start_s!r} on {uid(row.split, row.clip_id)}; must be whole seconds")
    if row.label and row.dataset in NO_LABEL_DATASETS:
        raise SchemaError(f"label: set on {uid(row.split, row.clip_id)}; {row.dataset} rows carry no label")
    allowed_folds = FOLD_RANGES.get(row.dataset)
    if allowed_folds is None:
        if row.fold is not None:
            raise SchemaError(f"fold: {row.fold!r} on {uid(row.split, row.clip_id)}; {row.dataset} has no folds")
    elif row.fold not in allowed_folds:
        raise SchemaError(f"fold: {row.fold!r} on {uid(row.split, row.clip_id)}; expected {allowed_folds[0]} to {allowed_folds[-1]}")
    if row.uploader_key and not _UPLOADER_KEY.fullmatch(row.uploader_key):
        raise SchemaError(f"uploader_key: not 12 lowercase hex characters on {uid(row.split, row.clip_id)}")


def validate_list_row(row: ListRow) -> None:
    """Raise SchemaError naming the first field of `row` that breaks the contract."""
    owner = LISTS.get(row.list_name)
    if owner is None:
        raise SchemaError(f"list_name: {row.list_name!r} is not one of the {len(LISTS)} lists")
    if row.owner != owner:
        raise SchemaError(f"owner: {row.owner!r} on list {row.list_name!r}, which {owner!r} owns")
    if row.family not in FAMILIES:
        raise SchemaError(f"family: {row.family!r} on list {row.list_name!r}")
    if not row.source_id:
        raise SchemaError(f"source_id: empty on list {row.list_name!r}")
