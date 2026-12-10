import csv
from pathlib import Path

import pytest

from crosstalk.adapters.freesound import ADAPTERS, clotho, esc50, fsd50k, urbansound8k, wavcaps_fs
from crosstalk.adapters.freesound.__main__ import main
from crosstalk.pseudonym import uploader_key
from crosstalk.schema import CanonicalRow, validate_row

SAMPLES = Path(__file__).resolve().parent / "data" / "freesound"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
ALICE = "bba716f5daaf"
BOB = "7a3edf61ac47"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


def all_sample_rows() -> list[CanonicalRow]:
    return [row for adapter in ADAPTERS.values() for row in adapter(SAMPLES, "t")]


def test_uploader_key():
    assert uploader_key("Alice Example") == ALICE
    assert uploader_key("bob_sound") == BOB
    assert uploader_key("ALICE EXAMPLE") == ALICE
    assert uploader_key("") == ""


def test_registry_has_the_five_freesound_datasets():
    assert set(ADAPTERS) == {"esc50", "us8k", "fsd50k", "clotho", "wavcaps_fs"}


def test_esc50_rows():
    rows = {row.clip_id: row for row in esc50.rows(SAMPLES, "t")}
    first = rows["1-100032-A-0.wav"]
    assert first == CanonicalRow("esc50", "esc50", "1-100032-A-0.wav", "freesound", "100032", None, "dog", 1, ALICE)
    assert rows["2-100210-B-36.wav"].fold == 2 and rows["2-100210-B-36.wav"].uploader_key == BOB
    assert rows["5-9999-A-10.wav"].uploader_key == ""  # no LICENSE line for this clip


def test_us8k_rows():
    rows = {row.clip_id: row for row in urbansound8k.rows(SAMPLES, "t")}
    assert rows["9201-3-0-0"] == CanonicalRow("us8k", "us8k", "9201-3-0-0", "freesound", "9201", None, "dog_bark", 5, "")
    assert rows["9202-9-1-0"].fold == 10 and rows["9202-9-1-0"].label == "street_music"


def test_fsd50k_split_train_val():
    rows = {row.clip_id: row for row in fsd50k.rows(SAMPLES, "t")}
    assert {clip: row.split for clip, row in rows.items()} == {
        "9001": "fsd50k_train", "9002": "fsd50k_val", "9004": "fsd50k_train", "9003": "fsd50k_eval",
    }
    assert rows["9001"].label == "/m/0bt9lr,/m/05tny_" and rows["9001"].uploader_key == ALICE
    assert rows["9004"].uploader_key == ""  # no clip info for this clip


def test_clotho_not_found():
    rows = {row.clip_id: row for row in clotho.rows(SAMPLES, "t")}
    assert rows["dev two.wav"].source_id == "" and rows["dev two.wav"].uploader_key == ""
    assert rows["val one.wav"].source_id == "9102" and rows["val one.wav"].split == "clotho_val"
    assert len(rows) == 4


def test_clotho_encodings():
    clip_ids = {row.clip_id for row in clotho.rows(SAMPLES, "t")}
    assert "café rain.wav" in clip_ids  # development is latin-1
    assert "café eval.wav" in clip_ids  # evaluation is UTF-8


def test_wavcaps_rows_and_bad_id_dropped():
    rows = list(wavcaps_fs.rows(SAMPLES, "t"))
    assert rows == [
        CanonicalRow("wavcaps_fs", "wavcaps_fs", "9001", "freesound", "9001", None, "", None, ALICE),
        CanonicalRow("wavcaps_fs", "wavcaps_fs", "9301", "freesound", "9301", None, "", None, BOB),
    ]


def test_no_labels_where_barred():
    barred = [row for row in all_sample_rows() if row.dataset in ("clotho", "wavcaps_fs")]
    assert len(barred) == 6
    assert all(row.label == "" for row in barred)


def test_every_row_validates():
    rows = all_sample_rows()
    assert len(rows) == 17
    for row in rows:
        validate_row(row)


def test_no_uploader_names_in_rows():
    rows = all_sample_rows()
    assert sum(1 for row in rows if row.uploader_key) >= 8, "the samples must name uploaders, or this proves nothing"
    for row in rows:
        for value in row:
            assert "alice" not in str(value).lower() and "bob_sound" not in str(value).lower(), row


def test_cli_writes_one_row_file_per_dataset(tmp_path):
    out = tmp_path / "rows"
    assert main(["--raw", str(SAMPLES), "--out", str(out)]) == 0
    assert sorted(path.name for path in out.iterdir()) == ["clotho.csv", "esc50.csv", "fsd50k.csv", "us8k.csv", "wavcaps_fs.csv"]
    with open(out / "clotho.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(CanonicalRow._fields)
        rows = list(reader)
    assert [r["source_id"] for r in rows if r["clip_id"] == "dev two.wav"] == [""]
    assert all(r["start_s"] == "" and r["fold"] == "" for r in rows)
    text = "".join(path.read_text(encoding="utf-8") for path in out.iterdir()).lower()
    assert "alice" not in text and "bob_sound" not in text
    log_text = "".join(path.read_text(encoding="utf-8") for path in (tmp_path / "build" / "logs").iterdir()).lower()
    assert "rows_out" in log_text and "alice" not in log_text and "bob_sound" not in log_text


@pytest.mark.live
def test_real_files_row_counts():
    if not RAW.exists():
        pytest.skip("data/raw/ is not fetched")
    counts, sources, empty = {}, {}, 0
    for adapter in ADAPTERS.values():
        seen = set()
        for row in adapter(RAW, "live"):
            validate_row(row)
            counts[row.split] = counts.get(row.split, 0) + 1
            sources.setdefault(row.dataset, set()).add(row.source_id)
            empty += row.dataset == "clotho" and row.source_id == ""
            assert (row.split, row.clip_id) not in seen, row
            seen.add((row.split, row.clip_id))
    assert counts == {
        "esc50": 2000, "us8k": 8732, "fsd50k_train": 36796, "fsd50k_val": 4170, "fsd50k_eval": 10231,
        "clotho_dev": 3839, "clotho_val": 1045, "clotho_eval": 1045, "wavcaps_fs": 262300,
    }
    assert len(sources["esc50"]) == 1524 and len(sources["us8k"]) == 1297
    assert empty == 19
