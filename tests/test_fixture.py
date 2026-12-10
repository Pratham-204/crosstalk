"""The fixture is the seam both lanes test against, so its rows must obey the contract they illustrate."""
import csv
from collections import Counter
from pathlib import Path

import pytest

from crosstalk.schema import (
    LISTS,
    SPLITS,
    CanonicalRow,
    ListRow,
    uid,
    validate_list_row,
    validate_row,
)

TINY = Path(__file__).resolve().parent.parent / "fixtures" / "tiny"
DATASETS = sorted({info.dataset for info in SPLITS.values()})
MODEL_COLUMNS = [
    "model", "paper_url", "role", "dataset", "split", "metric", "value", "quote", "quote_url", "status",
    "coverage", "exposure_type", "caveat",
]


def read_rows(dataset: str) -> list[CanonicalRow]:
    with open(TINY / "rows" / f"{dataset}.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(CanonicalRow._fields), dataset
        return [
            CanonicalRow(
                dataset=r["dataset"], split=r["split"], clip_id=r["clip_id"], family=r["family"],
                source_id=r["source_id"], start_s=int(r["start_s"]) if r["start_s"] else None, label=r["label"],
                fold=int(r["fold"]) if r["fold"] else None, uploader_key=r["uploader_key"],
            )
            for r in reader
        ]


def all_rows() -> list[CanonicalRow]:
    return [row for dataset in DATASETS for row in read_rows(dataset)]


def test_every_dataset_has_a_row_file_and_every_row_is_canonical():
    for dataset in DATASETS:
        for row in read_rows(dataset):
            assert row.dataset == dataset
            validate_row(row)


def test_uids_are_unique():
    counts = Counter(uid(row.split, row.clip_id) for row in all_rows())
    assert [key for key, n in counts.items() if n > 1] == []


def test_list_rows_are_canonical():
    with open(TINY / "rows" / "lists.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(ListRow._fields)
        rows = [ListRow(**r) for r in reader]
    assert rows
    for row in rows:
        validate_list_row(row)


def test_fixture_cases_are_present():
    by_split = {}
    for row in all_rows():
        by_split.setdefault(row.split, []).append(row)
    sources = {split: {r.source_id for r in rows} for split, rows in by_split.items()}
    # a training split, a validation split and a benchmark each share a recording with a benchmark
    assert "1001" in sources["esc50"] & sources["fsd50k_train"] & sources["wavcaps_fs"]
    assert "1002" in sources["us8k"] & sources["fsd50k_val"]
    assert "1003" in sources["esc50"] & sources["fsd50k_eval"] & sources["wavcaps_fs"]
    assert "1004" in sources["clotho_eval"] & sources["fsd50k_train"]
    # fold overlap: recording 1001 has ESC-50 clips in two folds
    assert {r.fold for r in by_split["esc50"] if r.source_id == "1001"} == {1, 2}
    # a Clotho clip with no recording keeps its row
    assert [r for r in by_split["clotho_dev"] if r.source_id == ""]
    # a split with no rows at all, which the store must still give a Split node
    assert "audioset_balanced" not in by_split
    # YouTube: an unknown start stays None, and one video sits in a single split (the core rule drops it)
    assert [r for r in by_split["wavcaps_as"] if r.start_s is None]
    videos = Counter(r.source_id for r in all_rows() if r.family == "youtube")
    assert videos["fixtureVidF"] == 1


def test_no_raw_style_names_in_the_fixture():
    files = [path for path in TINY.rglob("*") if path.is_file()]
    assert len(files) >= 12, "the fixture is missing, so this search would prove nothing"
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        assert "alice" not in text and "bob_sound" not in text, path


def test_models_csv_header_and_roles():
    with open(TINY / "models.csv", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == MODEL_COLUMNS
        rows = list(reader)
    assert {r["role"] for r in rows} == {"trained_on", "reports", "applied", "cleaned_against", "overlap_statement"}
    statements = Counter(r["model"] for r in rows if r["role"] == "overlap_statement")
    assert statements == {model: 1 for model in {r["model"] for r in rows}}
    for r in rows:
        if r["role"] == "applied":
            assert r["split"] in LISTS
        if r["role"] in ("reports", "cleaned_against"):
            assert r["split"] in SPLITS


@pytest.mark.parametrize("name", ["class_map.csv"])
def test_class_map_header(name):
    with open(TINY / name, encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == ["dataset", "class", "audioset_mid", "audioset_name", "note"]
