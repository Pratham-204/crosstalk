"""models/models.csv against the contract in schema.md ("Model data") and its two sources in models/source/."""
import csv
from collections import Counter
from pathlib import Path

import pytest

from crosstalk.schema import LISTS, SPLITS

MODELS = Path(__file__).resolve().parent.parent / "models"
COLUMNS = ["model", "paper_url", "role", "dataset", "split", "metric", "value", "quote", "quote_url", "status",
           "coverage", "exposure_type", "caveat"]
SOURCE_COLUMNS = COLUMNS[:10]
ROLES = {"trained_on", "reports", "applied", "cleaned_against", "overlap_statement"}
STATUSES = {"confirmed", "partial", "unclear"}
EXPOSURE_TYPES = {"audio and labels", "audio and captions", "audio only", "self-supervised"}
NO_STATEMENT = "No statement on overlap in the paper"
TABLE_MODELS = {"Pengi", "Microsoft CLAP 2022", "Microsoft CLAP 2023", "LTU", "AudioLDM-L-Full", "CAV-MAE", "GAMA"}
MITIGATION_MODELS = {"WavCaps HTSAT-BERT", "LAION-CLAP", "MMAudio"}


def read(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


@pytest.fixture(scope="module")
def table() -> list[dict]:
    header, rows = read(MODELS / "models.csv")
    assert header == COLUMNS
    return rows


@pytest.fixture(scope="module")
def lines(table) -> dict[int, dict]:
    """CSV line number (header is line 1) -> row; a TRAINED_ON edge_id is this number."""
    return dict(enumerate(table, start=2))


@pytest.fixture(scope="module")
def split_map() -> dict[str, list[dict]]:
    _, rows = read(MODELS / "split_map.csv")
    mapped: dict[str, list[dict]] = {}
    for row in rows:
        mapped.setdefault(row["table_split"], []).append(row)
    return mapped


def test_first_ten_columns_copy_v2_line_for_line(lines):
    """Same order, so a line number in models.csv is the line number schema.md cites in model-table-v2.csv."""
    _, source = read(MODELS / "source" / "model-table-v2.csv")
    assert len(source) == 115
    for line, row in enumerate(source, start=2):
        assert {column: lines[line][column] for column in SOURCE_COLUMNS} == {c: row[c] for c in SOURCE_COLUMNS}, line


def test_models_are_the_table_seven_and_the_three_mitigations(table):
    assert {row["model"] for row in table} == TABLE_MODELS | MITIGATION_MODELS


def test_k2c_row_is_left_out(table):
    """Seed line 18, LAION-CLAP (CLAP+K2C Aug.) with VGGSound 46.2, is left out on purpose (schema.md s6)."""
    _, seed = read(MODELS / "source" / "model-table-seed.csv")
    assert seed[18 - 2]["model"] == "LAION-CLAP (CLAP+K2C Aug.)"
    assert not any("K2C" in row["model"] or row["value"] == "46.2" for row in table)


def test_roles_and_one_paper_url_per_model(table):
    papers: dict[str, set[str]] = {}
    for row in table:
        assert row["role"] in ROLES, row
        assert row["quote"] and row["quote_url"].startswith("https://"), row
        assert row["paper_url"].startswith("https://"), row
        papers.setdefault(row["model"], set()).add(row["paper_url"])
    assert all(len(urls) == 1 for urls in papers.values()), papers


def test_trained_on_rows(table, split_map):
    rows = [row for row in table if row["role"] == "trained_on"]
    assert len(rows) == 48
    for row in rows:
        assert row["status"] in STATUSES, row
        assert row["exposure_type"] in EXPOSURE_TYPES, row
        assert row["coverage"] in ("", "full", "subset"), row
        assert row["split"] in split_map or row["split"] in SPLITS, row
        assert not (row["metric"] or row["value"] or row["caveat"]), row


def test_coverage_overrides_are_ltus_two_quoted_subsets(lines):
    """schema.md s6: LTU's 500K sample of AudioSet-2M and its WavCaps FreeSound clips under 10 s."""
    overridden = {line: row for line, row in lines.items() if row["coverage"]}
    assert set(overridden) == {70, 80}
    assert all(row["model"] == "LTU" and row["coverage"] == "subset" for row in overridden.values())
    assert "500K subset" in overridden[70]["quote"] and "shorter than 10" in overridden[80]["quote"]


def test_ltu_has_two_audioset_2m_edges(lines):
    """Line 70 is the 500K sample (subset), line 82 the encoder fine-tuned on AudioSet-2M (full)."""
    assert [line for line, row in lines.items()
            if row["model"] == "LTU" and row["split"] == "audioset_2m_train"] == [70, 82]
    assert lines[82]["coverage"] == "" and lines[82]["status"] == "confirmed"


def test_reports_rows(table):
    rows = [row for row in table if row["role"] == "reports"]
    assert len(rows) == 67
    assert len({(row["model"], row["split"]) for row in rows}) == 29
    for row in rows:
        assert SPLITS[row["split"]].role == "benchmark", row
        assert row["metric"], row
        float(row["value"])
        assert row["status"] in STATUSES, row
        assert not (row["coverage"] or row["exposure_type"]), row


def test_caveats_are_the_papers_own_labels(lines):
    caveats = {line: row["caveat"] for line, row in lines.items() if row["caveat"]}
    assert set(caveats) == {14, 15, 83, 86, 87}
    assert all(lines[line]["role"] == "reports" for line in caveats)
    assert caveats[83].startswith("ZS-: Weak zero-shot evaluation") and lines[83]["split"] == "esc50"
    assert "not consider this a pure zero-shot setup" in caveats[14] and lines[14]["split"] == "fsd50k_eval"
    assert "901 audio clips" in caveats[87] and lines[87]["split"] == "audiocaps_test"


def test_one_overlap_statement_per_model(table):
    statements = [row for row in table if row["role"] == "overlap_statement"]
    assert Counter(row["model"] for row in statements) == Counter(TABLE_MODELS | MITIGATION_MODELS)
    for row in statements:
        assert not (row["dataset"] or row["split"] or row["status"] or row["coverage"] or row["exposure_type"]), row
    by_model = {row["model"]: row["quote"] for row in statements}
    assert by_model["AudioLDM-L-Full"] == NO_STATEMENT
    assert "not seen by Pengi during training" in by_model["Pengi"]


def test_mitigation_rows(table):
    """Seed lines 19, 22 and 23: APPLIED and CLEANED_AGAINST only, no TRAINED_ON or REPORTS (schema.md s6)."""
    edges = {(row["model"], row["role"], row["split"]) for row in table if row["role"] in ("applied", "cleaned_against")}
    assert edges == {
        ("WavCaps HTSAT-BERT", "applied", "ub8k_esc50_vggsound"),
        ("WavCaps HTSAT-BERT", "applied", "all_ac"),
        ("WavCaps HTSAT-BERT", "applied", "test_ac"),
        ("LAION-CLAP", "cleaned_against", "esc50"),
        ("LAION-CLAP", "cleaned_against", "us8k"),
        ("MMAudio", "cleaned_against", "vggsound_test"),
        ("MMAudio", "cleaned_against", "audiocaps_test"),
    }
    for row in table:
        if row["role"] == "applied":
            assert row["split"] in LISTS and LISTS[row["split"]] == "WavCaps"
        if row["role"] in ("applied", "cleaned_against"):
            assert row["status"] == "confirmed", row
            assert row["split"] in LISTS or SPLITS[row["split"]].role == "benchmark", row
        if row["model"] in MITIGATION_MODELS:
            assert row["role"] not in ("trained_on", "reports"), row
    laion = [row for row in table if row["model"] == "LAION-CLAP" and row["role"] == "cleaned_against"]
    assert all(row["quote"].startswith("Table 4:") and row["quote_url"] == "https://retrocirce.github.io/appendix/"
               for row in laion)


def test_no_reported_model_has_a_mitigation_edge(table):
    """schema.md s6: none of the seven reported models has an APPLIED or CLEANED_AGAINST edge."""
    assert not any(row["model"] in TABLE_MODELS and row["role"] in ("applied", "cleaned_against") for row in table)
