import json
import re

import pytest

from crosstalk import log
from crosstalk.schema import (
    LISTS,
    SPLITS,
    CanonicalRow,
    ListRow,
    SchemaError,
    SplitInfo,
    uid,
    validate_list_row,
    validate_row,
)

# split -> (dataset, family, role, matrix_row, matrix_col), copied from the plan's split table.
EXPECTED_SPLITS = {
    "esc50": ("esc50", "freesound", "benchmark", False, True),
    "us8k": ("us8k", "freesound", "benchmark", False, True),
    "fsd50k_train": ("fsd50k", "freesound", "training", True, False),
    "fsd50k_val": ("fsd50k", "freesound", "validation", True, False),
    "fsd50k_eval": ("fsd50k", "freesound", "benchmark", False, True),
    "clotho_dev": ("clotho", "freesound", "training", True, False),
    "clotho_val": ("clotho", "freesound", "validation", True, True),
    "clotho_eval": ("clotho", "freesound", "benchmark", False, True),
    "wavcaps_fs": ("wavcaps_fs", "freesound", "training", True, False),
    "wavcaps_as": ("wavcaps_as", "youtube", "training", True, False),
    "audiocaps_train": ("audiocaps", "youtube", "training", True, False),
    "audiocaps_val": ("audiocaps", "youtube", "validation", False, True),
    "audiocaps_test": ("audiocaps", "youtube", "benchmark", False, True),
    "audioset_balanced": ("audioset", "youtube", "training", True, False),
    "audioset_unbalanced": ("audioset", "youtube", "training", True, False),
    "audioset_eval": ("audioset", "youtube", "benchmark", False, True),
    "vggsound_train": ("vggsound", "youtube", "training", True, False),
    "vggsound_test": ("vggsound", "youtube", "benchmark", False, True),
}


def esc50_row(**changes) -> CanonicalRow:
    base = CanonicalRow(
        dataset="esc50",
        split="esc50",
        clip_id="1-100032-A-0.wav",
        family="freesound",
        source_id="100032",
        start_s=None,
        label="dog",
        fold=1,
        uploader_key="bba716f5daaf",
    )
    return base._replace(**changes)


def matrix_pairs(family: str) -> list[tuple[str, str]]:
    rows = [name for name, info in SPLITS.items() if info.family == family and info.matrix_row]
    cols = [name for name, info in SPLITS.items() if info.family == family and info.matrix_col]
    return [(row, col) for row in rows for col in cols if row != col]


def test_splits_table():
    assert set(SPLITS) == set(EXPECTED_SPLITS)
    for name, expected in EXPECTED_SPLITS.items():
        assert SPLITS[name] == SplitInfo(*expected), name


def test_pair_counts():
    assert len(matrix_pairs("freesound")) == 24
    assert len(matrix_pairs("youtube")) == 20


def test_uid():
    assert uid("esc50", "1-100032-A-0.wav") == "esc50:1-100032-A-0.wav"


def test_label_rejected_on_no_label_dataset():
    row = CanonicalRow(
        dataset="wavcaps_fs",
        split="wavcaps_fs",
        clip_id="1001",
        family="freesound",
        source_id="1001",
        start_s=None,
        label="dog",
        fold=None,
        uploader_key="",
    )
    with pytest.raises(SchemaError, match="label"):
        validate_row(row)
    validate_row(row._replace(label=""))


def test_start_rejected_on_freesound():
    validate_row(esc50_row())
    with pytest.raises(SchemaError, match="start_s"):
        validate_row(esc50_row(start_s=0))


def test_uploader_key_format():
    with pytest.raises(SchemaError, match="uploader_key"):
        validate_row(esc50_row(uploader_key="ABC"))
    validate_row(esc50_row(uploader_key="bba716f5daaf"))
    validate_row(esc50_row(uploader_key=""))


def test_empty_source_only_for_clotho():
    clotho = CanonicalRow(
        dataset="clotho",
        split="clotho_dev",
        clip_id="dev_no_source.wav",
        family="freesound",
        source_id="",
        start_s=None,
        label="",
        fold=None,
        uploader_key="",
    )
    validate_row(clotho)
    with pytest.raises(SchemaError, match="source_id"):
        validate_row(esc50_row(source_id=""))


def test_lists():
    assert LISTS == {
        "ub8k_esc50_vggsound": "WavCaps",
        "all_ac": "WavCaps",
        "test_ac": "WavCaps",
        "dcase2024": "DCASE 2024",
    }


def test_log_event_writes_json_line(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rid = log.new_run_id()
    assert re.fullmatch(r"\d{8}T\d{6}-[0-9a-f]{6}", rid)
    log.log_event(rid, "fetch", "file_ok", bytes=3)
    lines = (tmp_path / "build" / "logs" / f"{rid}.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["run_id"] == rid
    assert record["stage"] == "fetch"
    assert record["event"] == "file_ok"
    assert record["bytes"] == 3


def test_fold_range_per_dataset():
    with pytest.raises(SchemaError, match="fold"):
        validate_row(esc50_row(fold=6))
    with pytest.raises(SchemaError, match="fold"):
        validate_row(esc50_row(fold=None))
    fsd = CanonicalRow("fsd50k", "fsd50k_train", "1001", "freesound", "1001", None, "/m/0bt9lr", None, "")
    validate_row(fsd)
    with pytest.raises(SchemaError, match="fold"):
        validate_row(fsd._replace(fold=1))


def test_split_must_belong_to_dataset_and_family():
    with pytest.raises(SchemaError, match="split"):
        validate_row(esc50_row(split="esc51"))
    with pytest.raises(SchemaError, match="dataset"):
        validate_row(esc50_row(split="us8k"))
    with pytest.raises(SchemaError, match="family"):
        validate_row(esc50_row(family="youtube"))


def test_youtube_start_is_whole_seconds_or_none():
    clip = CanonicalRow("audioset", "audioset_eval", "vid_30", "youtube", "vid", 30, "/m/0bt9lr", None, "")
    validate_row(clip)
    validate_row(clip._replace(start_s=None))
    with pytest.raises(SchemaError, match="start_s"):
        validate_row(clip._replace(start_s=-1))
    with pytest.raises(SchemaError, match="start_s"):
        validate_row(clip._replace(start_s=30.5))


def test_list_row_rules():
    validate_list_row(ListRow("dcase2024", "DCASE 2024", "freesound", "1004"))
    with pytest.raises(SchemaError, match="list_name"):
        validate_list_row(ListRow("dcase2023", "DCASE 2024", "freesound", "1004"))
    with pytest.raises(SchemaError, match="owner"):
        validate_list_row(ListRow("dcase2024", "WavCaps", "freesound", "1004"))
    with pytest.raises(SchemaError, match="family"):
        validate_list_row(ListRow("all_ac", "WavCaps", "vimeo", "1004"))
    with pytest.raises(SchemaError, match="source_id"):
        validate_list_row(ListRow("all_ac", "WavCaps", "youtube", ""))
