import csv
from pathlib import Path

import pytest

from crosstalk.adapters.youtube import ADAPTERS, audiocaps, audioset, vggsound, wavcaps_as
from crosstalk.adapters.youtube.__main__ import main
from crosstalk.schema import SPLITS, CanonicalRow, validate_row

SAMPLES = Path(__file__).resolve().parent / "data" / "youtube"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


def all_sample_rows() -> list[CanonicalRow]:
    return [row for adapter in ADAPTERS.values() for row in adapter(SAMPLES, "t")]


def test_registry_has_the_four_youtube_datasets():
    assert set(ADAPTERS) == {"audioset", "vggsound", "audiocaps", "wavcaps_as"}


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


def test_audiocaps_one_row_per_clip():
    rows = list(audiocaps.rows(SAMPLES, "t"))
    assert [(row.split, row.clip_id) for row in rows] == [
        ("audiocaps_train", "vidHHHHHHHH_20"),
        ("audiocaps_val", "vidIIIIIIII_30"),
        ("audiocaps_test", "vidCCCCCCCC_0"),
        ("audiocaps_test", "vidJJJJJJJJ_40"),
    ]
    assert all(row.label == "" and row.start_s is not None for row in rows)


def test_wavcaps_as_borrows_audioset_start():
    rows = {row.clip_id: row for row in wavcaps_as.rows(SAMPLES, "t")}
    assert rows == {
        "YvidAAAAAAAA.wav": CanonicalRow("wavcaps_as", "wavcaps_as", "YvidAAAAAAAA.wav", "youtube", "vidAAAAAAAA",
                                         30, "", None, ""),
        "YvidBBBBBBBB.wav": CanonicalRow("wavcaps_as", "wavcaps_as", "YvidBBBBBBBB.wav", "youtube", "vidBBBBBBBB",
                                         None, "", None, ""),  # only VGGSound has it, so no AudioSet start
        "Y-vidDDDDDDD.wav": CanonicalRow("wavcaps_as", "wavcaps_as", "Y-vidDDDDDDD.wav", "youtube", "-vidDDDDDDD",
                                         12, "", None, ""),
    }


def test_every_row_validates_and_uids_are_unique():
    rows = all_sample_rows()
    assert len(rows) == 14
    seen = set()
    for row in rows:
        validate_row(row)
        assert (row.split, row.clip_id) not in seen, row
        seen.add((row.split, row.clip_id))


def test_cli_writes_one_row_file_per_dataset(tmp_path):
    out = tmp_path / "rows"
    assert main(["--raw", str(SAMPLES), "--out", str(out)]) == 0
    assert sorted(path.name for path in out.iterdir()) == ["audiocaps.csv", "audioset.csv", "vggsound.csv",
                                                           "wavcaps_as.csv"]
    with open(out / "wavcaps_as.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(CanonicalRow._fields)
        starts = {r["clip_id"]: r["start_s"] for r in reader}
    assert starts["YvidBBBBBBBB.wav"] == "" and starts["YvidAAAAAAAA.wav"] == "30"
    log_text = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "build" / "logs").iterdir())
    assert "extra_caption" in log_text and "no_audioset_start" in log_text


@pytest.mark.live
def test_real_files_row_counts():
    if not (RAW / "audioset").exists():
        pytest.skip("data/raw/ is not fetched")
    counts, missing_start = {}, 0
    for adapter in ADAPTERS.values():
        seen = set()
        for row in adapter(RAW, "live"):
            validate_row(row)
            counts[row.split] = counts.get(row.split, 0) + 1
            missing_start += row.start_s is None
            assert (row.split, row.clip_id) not in seen, row
            seen.add((row.split, row.clip_id))
    assert counts == {
        "audioset_eval": 20371, "audioset_balanced": 22160, "audioset_unbalanced": 2041789,
        "vggsound_train": 183730, "vggsound_test": 15446,
        "audiocaps_train": 49838, "audiocaps_val": 495, "audiocaps_test": 975, "wavcaps_as": 108317,
    }
    assert all(SPLITS[split].family == "youtube" for split in counts)
    assert missing_start == 0  # every WavCaps AudioSet-SL video is in an AudioSet table (schema.md s6)
