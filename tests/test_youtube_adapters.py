import csv
from pathlib import Path

import pytest

from crosstalk.adapters.youtube import ADAPTERS, audioset, vggsound
from crosstalk.adapters.youtube.__main__ import main
from crosstalk.schema import SPLITS, CanonicalRow, validate_row

SAMPLES = Path(__file__).resolve().parent / "data" / "youtube"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


def all_sample_rows() -> list[CanonicalRow]:
    return [row for adapter in ADAPTERS.values() for row in adapter(SAMPLES, "t")]


def test_registry_has_the_b1_datasets():
    assert set(ADAPTERS) == {"audioset", "vggsound"}


def test_audioset_rows_one_per_segment():
    rows = {row.clip_id: row for row in audioset.rows(SAMPLES, "t")}
    assert rows["vidAAAAAAAA_30"] == CanonicalRow(
        "audioset", "audioset_eval", "vidAAAAAAAA_30", "youtube", "vidAAAAAAAA", 30, "/m/0bt9lr,/m/068hy", None, "")
    assert {clip: row.split for clip, row in rows.items()} == {
        "vidAAAAAAAA_30": "audioset_eval", "-vidDDDDDDD_12": "audioset_eval",
        "vidGGGGGGGG_0": "audioset_balanced",
        "vidCCCCCCCC_0": "audioset_unbalanced", "vidFFFFFFFF_10": "audioset_unbalanced",
    }


def test_audioset_fractional_start_truncates():
    row = next(row for row in audioset.rows(SAMPLES, "t") if row.source_id == "-vidDDDDDDD")
    assert row.start_s == 12 and row.clip_id == "-vidDDDDDDD_12"


def test_vggsound_rows_and_drops():
    rows = list(vggsound.rows(SAMPLES, "t"))
    assert rows == [
        CanonicalRow("vggsound", "vggsound_test", "vidBBBBBBBB_10", "youtube", "vidBBBBBBBB", 10,
                     "male speech, man speaking", None, ""),
        CanonicalRow("vggsound", "vggsound_train", "vidEEEEEEEE_0", "youtube", "vidEEEEEEEE", 0,
                     "people whistling", None, ""),
    ]


def test_every_row_validates_and_uids_are_unique():
    rows = all_sample_rows()
    assert len(rows) == 7
    seen = set()
    for row in rows:
        validate_row(row)
        assert (row.split, row.clip_id) not in seen, row
        seen.add((row.split, row.clip_id))


def test_cli_writes_one_row_file_per_dataset(tmp_path):
    out = tmp_path / "rows"
    assert main(["--raw", str(SAMPLES), "--out", str(out)]) == 0
    assert sorted(path.name for path in out.iterdir()) == ["audioset.csv", "vggsound.csv"]
    with open(out / "vggsound.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(CanonicalRow._fields)
        rows = list(reader)
    assert all(r["fold"] == "" and r["uploader_key"] == "" for r in rows)
    log_text = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "build" / "logs").iterdir())
    assert "bad_ytid_or_start" in log_text and "unknown_split" in log_text


@pytest.mark.live
def test_real_files_row_counts():
    if not (RAW / "audioset").exists():
        pytest.skip("data/raw/ is not fetched")
    counts = {}
    for adapter in ADAPTERS.values():
        seen = set()
        for row in adapter(RAW, "live"):
            validate_row(row)
            counts[row.split] = counts.get(row.split, 0) + 1
            assert (row.split, row.clip_id) not in seen, row
            seen.add((row.split, row.clip_id))
    assert counts == {
        "audioset_eval": 20371, "audioset_balanced": 22160, "audioset_unbalanced": 2041789,
        "vggsound_train": 183730, "vggsound_test": 15446,
    }
    assert all(SPLITS[split].family == "youtube" for split in counts)
