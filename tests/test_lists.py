import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from crosstalk.adapters import lists
from crosstalk.schema import LISTS, ListRow, validate_list_row

SAMPLES = Path(__file__).resolve().parent / "data" / "lists"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


def sample_rows() -> list[ListRow]:
    return list(lists.rows(SAMPLES, "t"))


def logged(tmp_path) -> dict[str, dict]:
    lines = [json.loads(line) for path in (tmp_path / "build" / "logs").iterdir() for line in path.read_text(encoding="utf-8").splitlines()]
    return {record["list_name"]: record for record in lines if record["event"] == "list_done"}


def test_wavcaps_list_both_families():
    rows = [row for row in sample_rows() if row.list_name == "ub8k_esc50_vggsound"]
    assert ListRow("ub8k_esc50_vggsound", "WavCaps", "freesound", "9001") in rows
    assert ListRow("ub8k_esc50_vggsound", "WavCaps", "youtube", "fixtureVidA") in rows
    assert Counter(row.family for row in rows) == {"freesound": 2, "youtube": 2}
    assert all(not row.source_id.startswith("Y") or len(row.source_id) != 16 for row in rows)


def test_duplicates_dropped(tmp_path):
    rows = sample_rows()
    assert rows.count(ListRow("ub8k_esc50_vggsound", "WavCaps", "freesound", "9001")) == 1
    assert rows.count(ListRow("ub8k_esc50_vggsound", "WavCaps", "youtube", "fixtureVidA")) == 1
    assert logged(tmp_path)["ub8k_esc50_vggsound"]["drops"] == {"duplicate": 2, "malformed": 1}


def test_dcase_csv(tmp_path):
    rows = [row for row in sample_rows() if row.list_name == "dcase2024"]
    assert rows == [ListRow("dcase2024", "DCASE 2024", "freesound", "9101"), ListRow("dcase2024", "DCASE 2024", "freesound", "9003")]
    assert logged(tmp_path)["dcase2024"]["drops"] == {"duplicate": 1}


def test_not_found_dropped(tmp_path):
    rows = sample_rows()
    assert all(row.source_id != "Not found" for row in rows)
    assert [row.source_id for row in rows if row.list_name == "all_ac" and row.family == "freesound"] == ["9101", "9102"]
    records = logged(tmp_path)
    assert records["all_ac"]["drops"] == {"not_found": 2}
    assert records["test_ac"]["drops"] == {"not_found": 1}
    assert records["all_ac"]["rows_in"] == 5 and records["all_ac"]["rows_out"] == 3


def test_every_list_row_validates_and_all_four_lists_appear():
    rows = sample_rows()
    for row in rows:
        validate_list_row(row)
    assert {row.list_name for row in rows} == set(LISTS)


def test_cli_writes_lists_csv(tmp_path):
    out = tmp_path / "rows"
    assert lists.main(["--raw", str(SAMPLES), "--out", str(out)]) == 0
    with open(out / "lists.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(ListRow._fields)
        assert len(list(reader)) == len(sample_rows())


@pytest.mark.live
def test_real_lists_counts():
    if not RAW.exists():
        pytest.skip("data/raw/ is not fetched")
    counts = Counter((row.list_name, row.family) for row in lists.rows(RAW, "live"))
    assert {name: counts[(name, "freesound")] for name in LISTS} == {
        "ub8k_esc50_vggsound": 2219, "all_ac": 5904, "test_ac": 2077, "dcase2024": 2079,
    }
    # DCASE's CSV has 2,080 entries and one of them reads "Not found", so 2,079 are Freesound IDs.
    assert {name: counts[(name, "youtube")] for name in LISTS} == {
        "ub8k_esc50_vggsound": 15510, "all_ac": 50725, "test_ac": 1451, "dcase2024": 0,
    }
