import csv
import re
from pathlib import Path

import pytest

from crosstalk import tier2

REPO = Path(__file__).resolve().parent.parent
HEADER = ["dataset", "class", "audioset_mid", "audioset_name", "note"]


def rows_of(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_class_map_is_at_the_repository_root():
    assert tier2.CLASS_MAP == REPO / "class_map.csv"
    with open(tier2.CLASS_MAP, encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == HEADER
    rows = rows_of(tier2.CLASS_MAP)
    assert len(rows) == 75
    assert {name: sum(1 for row in rows if row["dataset"] == name) for name in ("esc50", "us8k")} == {"esc50": 63, "us8k": 12}
    assert len({row["class"] for row in rows if row["dataset"] == "esc50"}) == 50
    assert len({row["class"] for row in rows if row["dataset"] == "us8k"}) == 10
    for row in rows:
        assert bool(row["audioset_mid"]) == bool(row["audioset_name"]), row
        assert not row["audioset_mid"] or re.fullmatch(r"/[mgt]/[0-9a-z_]+", row["audioset_mid"]), row


def test_load_class_map_keeps_the_rows_with_a_mid():
    loaded = tier2.load_class_map(tier2.CLASS_MAP)
    mapped = [row for row in rows_of(tier2.CLASS_MAP) if row["audioset_mid"]]
    assert loaded == [{"dataset": row["dataset"], "class": row["class"], "mid": row["audioset_mid"]} for row in mapped]
    assert len(loaded) < 75 and {"dataset": "esc50", "class": "dog", "mid": "/m/0bt9lr"} in loaded
    assert not any(entry["class"] == "pig" for entry in loaded)   # a class with no MID never matches


def test_load_class_map_rejects_another_header(tmp_path):
    path = tmp_path / "class_map.csv"
    path.write_text("dataset,class,mid\nesc50,dog,/m/0bt9lr\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        tier2.load_class_map(path)
