import csv
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from crosstalk.schema import SPLITS


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
ANSWER_KEY = ROOT / "tests" / "data" / "oracle" / "recon-overlap-matrix.csv"
COUNTS = ("eval_items_affected", "eval_split_size", "shared_sources")
PAIR = ("train_split", "eval_split", "level")
FOLDS = ("esc50", "us8k")
SIZES = {
    "esc50": 2_000, "us8k": 8_732, "fsd50k_train": 36_796,
    "fsd50k_val": 4_170, "fsd50k_eval": 10_231, "clotho_dev": 3_839,
    "clotho_val": 1_045, "clotho_eval": 1_045, "wavcaps_fs": 262_300,
    "wavcaps_as": 108_317, "audiocaps_train": 49_838, "audiocaps_val": 495,
    "audiocaps_test": 975, "audioset_balanced": 22_160,
    "audioset_unbalanced": 2_041_789, "audioset_eval": 20_371,
    "vggsound_train": 183_730, "vggsound_test": 15_446,
}


@pytest.fixture(scope="module")
def answer_key():
    with ANSWER_KEY.open(encoding="utf-8", newline="") as handle:
        rows = {tuple(row[k] for k in PAIR): tuple(int(row[k]) for k in COUNTS)
                for row in csv.DictReader(handle)}
    assert len(rows) == 111
    return rows


@pytest.fixture(scope="module")
def recount(tmp_path_factory):
    if not RAW.exists():
        pytest.skip("data/raw/ is not fetched")
    out = tmp_path_factory.mktemp("oracle") / "expected.json"
    # Run the real entry point with logs under the test's temporary folder.
    command = [sys.executable, "-m", "oracle.expected", "--raw", str(RAW), "--out", str(out)]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    result = subprocess.run(command, cwd=out.parent, env=env, capture_output=True, text=True)
    return result, out


def read_recount(recount):
    result, out = recount
    assert result.returncode == 0, result.stderr
    return json.loads(out.read_bytes())


def cell_counts(data):
    return {tuple(row[k] for k in PAIR): tuple(row[k] for k in COUNTS) for row in data["cells"]}


def assert_pair_set(cells):
    allowed = {("09", f"{split} (other folds)", split, "sound_id") for split in FOLDS}
    for family, query, levels in (("freesound", "01", ("sound_id",)),
                                  ("youtube", "02", ("video", "start", "window"))):
        names = {name for name, info in SPLITS.items() if info.family == family}
        rows = {name for name in names if SPLITS[name].matrix_row}
        cols = {name for name in names if SPLITS[name].matrix_col}
        benchmarks = {name for name in names if SPLITS[name].role == "benchmark"}
        allowed.update((query, a, b, level) for a in rows for b in cols if a != b for level in levels)
        allowed.update(("08", a, b, level) for a in benchmarks for b in benchmarks if a != b for level in levels)
    actual = [tuple(row[k] for k in ("query", *PAIR)) for row in cells]
    assert len(actual) == len(set(actual)), "duplicate cell"
    assert set(actual) == allowed
    assert dict(Counter(key[0] for key in actual)) == {"01": 24, "02": 60, "08": 30, "09": 2}
    assert sum(key[0] == "08" and key[3] == "sound_id" for key in actual) == 12


@pytest.mark.live
def test_reproduces_answer_key(recount, answer_key):
    actual = cell_counts(read_recount(recount))
    exact = {key: counts for key, counts in answer_key.items()
             if "fsd50k_dev" not in key and not any(s.startswith("vggsound_") for s in key[:2])}
    assert len(exact) == 70
    assert {key: actual.get(key) for key in exact} == exact


@pytest.mark.live
def test_vggsound_cells_not_below_recon(recount, answer_key):
    data = read_recount(recount)
    actual = cell_counts(data)
    assert data["split_sizes"]["vggsound_train"] == 183_730
    assert data["split_sizes"]["vggsound_test"] == 15_446
    bounds = {key: counts for key, counts in answer_key.items()
              if any(s.startswith("vggsound_") for s in key[:2])}
    assert len(bounds) == 36
    below = {key: (old, actual[key]) for key, old in bounds.items()
             if any(new_n < old_n for old_n, new_n in zip(old, actual[key], strict=True))}
    assert not below


@pytest.mark.live
def test_fsd50k_dev_split(recount, answer_key):
    actual = cell_counts(read_recount(recount))
    for split, train, val in (("esc50", 399, 60), ("us8k", 697, 180), ("clotho_eval", 54, 15)):
        train_count = actual["fsd50k_train", split, "sound_id"][0]
        val_count = actual["fsd50k_val", split, "sound_id"][0]
        assert (train_count, val_count) == (train, val)
        assert train_count + val_count == answer_key["fsd50k_dev", split, "sound_id"][0]


@pytest.mark.live
def test_pair_set(recount):
    data = read_recount(recount)
    assert_pair_set(data["cells"])
    assert data["split_sizes"] == SIZES


@pytest.mark.live
def test_dcase_on_list(recount):
    rows = {row["eval_split"]: row for row in read_recount(recount)["on_list"]}
    assert set(rows) == {"fsd50k_eval", "clotho_eval"}
    assert all(row["list_name"] == "dcase2024" for row in rows.values())
    assert rows["fsd50k_eval"]["eval_items"] == 83
    assert rows["clotho_eval"]["sources"] == 1_040


@pytest.mark.live
def test_wavcaps_any(recount):
    rows = {(row["train_split"], row["eval_split"]): row for row in read_recount(recount)["coverage"]
            if row["list_name"] == "wavcaps_any"}
    for key, affected, uncovered in ((("wavcaps_fs", "fsd50k_eval"), 7_755, 7_361),
                                     (("wavcaps_as", "audioset_eval"), 15_867, 9_831)):
        row = rows[key]
        assert row["eval_items_affected"] == affected
        assert row["eval_items_affected"] - row["covered"] == uncovered


def test_committed_oracle_contract():
    path = ROOT / "oracle" / "expected.json"
    assert path.is_file()
    content = path.read_bytes()
    data = json.loads(content)
    assert content == (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    assert set(data) == {"generated_by", "raw_sha256", "split_sizes", "cells", "coverage", "on_list"}
    assert data["generated_by"] == "oracle/expected.py"
    assert data["split_sizes"] == SIZES
    assert_pair_set(data["cells"])
    for row in data["cells"]:
        assert set(row) == {"query", *PAIR, *COUNTS}
        assert row["eval_split_size"] == SIZES[row["eval_split"]]
    pins = json.loads((ROOT / "sources.json").read_bytes())
    assert data["raw_sha256"] == {pin["file"]: pin["sha256"] for pin in pins
                                  if pin["file"] not in {"esc50/esc50_LICENSE", "fsd50k/FSD50K.metadata.zip"}}
    lists = {"ub8k_esc50_vggsound", "all_ac", "test_ac", "wavcaps_any"}
    wavcaps = {"freesound": "wavcaps_fs", "youtube": "wavcaps_as"}
    coverage = {(row["list_name"], row["train_split"], row["eval_split"]) for row in data["coverage"]}
    assert len(data["coverage"]) == len(coverage) == 36
    assert coverage == {(name, wavcaps[info.family], split) for name in lists
                        for split, info in SPLITS.items() if info.matrix_col}
    for row in data["coverage"]:
        assert set(row) == {"list_name", "train_split", "eval_split", "eval_items_affected", "covered"}
    assert {(row["list_name"], row["eval_split"]) for row in data["on_list"]} == {
        ("dcase2024", "fsd50k_eval"), ("dcase2024", "clotho_eval"),
    }
    assert len(data["on_list"]) == 2
    for row in data["on_list"]:
        assert set(row) == {"list_name", "eval_split", "eval_items", "sources"}
