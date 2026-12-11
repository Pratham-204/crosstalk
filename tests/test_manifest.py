"""clean-manifest and audit-manifest, on the fixture store (the counts match tests/test_queries.py)."""
import codecs
import csv
import io
import json
import os
import subprocess
import sys

import pytest

from crosstalk import cli, manifest
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT, open_store, run_file

FIXTURE = REPO_ROOT / "fixtures" / "tiny.rl"
QUERY_07 = REPO_ROOT / "queries" / "07-audit-manifest.cypher"
TRAIN = ["fsd50k_train", "wavcaps_fs"]
FORBIDDEN = ("same clip", "cheat", "inflat", "leak", "contaminat")
KEPT = [{"uid": "esc50:4-1005-A-0.wav", "split": "esc50", "clip_id": "4-1005-A-0.wav"},
        {"uid": "esc50:5-1099-A-9.wav", "split": "esc50", "clip_id": "5-1099-A-9.wav"}]
ZERO = "esc50: 0 of 2 listed clips (0.0%) share a source with a clip of fsd50k_train or wavcaps_fs."


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


def _run(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main([*argv, "--store", str(FIXTURE)])
    captured = capsys.readouterr()
    for word in FORBIDDEN:
        assert word not in (captured.out + captured.err).lower(), word
    return code, captured.out, captured.err


def _refused(capsys, *argv: str) -> str:
    """Bad input: exit code 2 and one line that starts with the command's name. Returns that line."""
    with pytest.raises(SystemExit) as stop:
        cli.main([*argv, "--store", str(FIXTURE)])
    assert stop.value.code == 2
    err = capsys.readouterr().err
    errors = [line for line in err.splitlines() if line.startswith(f"crosstalk {argv[0]}: error: ")]
    assert len(errors) == 1, err
    return errors[0]


def _events(err: str) -> list[dict]:
    return [json.loads(line) for line in err.splitlines() if line.startswith('{"ts"')]


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text, newline="")))


def _query_07(eval_split: str, train: list[str]) -> list[dict]:
    conn = open_store(FIXTURE)
    try:
        (rows,) = run_file(conn, QUERY_07, {"eval": eval_split, "train": train, "clip_ids": None})
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _split(eval_split: str) -> tuple[int, set[str]]:
    """The split's size and the uids the store holds for it."""
    conn = open_store(FIXTURE)
    try:
        size = conn.execute("MATCH (s:Split {name: $n}) RETURN s.size AS size", {"n": eval_split}).fetchall()[0]["size"]
        uids = {row["uid"] for row in conn.execute(
            "MATCH (c:Clip)-[:IN_SPLIT]->(:Split {name: $n}) RETURN c.uid AS uid", {"n": eval_split}).fetchall()}
    finally:
        conn.close()
    return size, uids


def _write(path, text: str, encoding: str = "utf-8"):
    path.write_bytes(text.encode(encoding))
    return path


# The frame

def test_usage_lists_both_commands(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "  clean-manifest" in out and "  audit-manifest" in out


# The design's own test: goal 5, "Re-auditing it returns zero."

def test_cleaning_then_auditing_reports_zero(capsys, tmp_path):
    clean = tmp_path / "out" / "clean.csv"   # --out makes the folder
    code, out, err = _run(capsys, "clean-manifest", "--eval", "esc50", "--train", *TRAIN, "--out", str(clean))
    assert code == 0 and out == ""   # with --out, nothing goes to stdout
    assert "esc50: 5 clips, 3 dropped, 2 kept" in err.splitlines()
    assert clean.read_bytes().decode("utf-8").splitlines()[0] == "uid,split,clip_id"
    code, out, _ = _run(capsys, "audit-manifest", str(clean), "--train", *TRAIN)
    assert code == 0
    assert out.splitlines()[0] == ZERO
    assert "eval_uid" not in out   # no affected clip, so no list
    assert "exposure, not effect" in out


def test_dropped_is_what_query_07_returns_and_kept_plus_dropped_is_the_split(capsys):
    dropped = {row["eval_uid"] for row in _query_07("esc50", TRAIN)}
    size, uids = _split("esc50")
    code, out, err = _run(capsys, "clean-manifest", "--eval", "esc50", "--train", *TRAIN)
    assert code == 0
    kept = [row["uid"] for row in _rows(out)]
    assert set(kept) == uids - dropped and len(kept) == len(set(kept))
    assert len(kept) + len(dropped) == size == 5
    assert kept == sorted(kept)   # ordered by uid
    assert f"esc50: {size} clips, {len(dropped)} dropped, {len(kept)} kept" in err.splitlines()


def test_stdout_is_csv_and_nothing_else():
    """The real process, so that `> manifest.csv` holds only CSV: UTF-8, one LF per row, on every system."""
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}   # this checkout's package, wherever pip's install points
    result = subprocess.run([sys.executable, "-m", "crosstalk.cli", "clean-manifest", "--eval", "esc50", "--train", *TRAIN,
                             "--store", str(FIXTURE)], capture_output=True, timeout=120, env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout == (b"uid,split,clip_id\n"
                             b"esc50:4-1005-A-0.wav,esc50,4-1005-A-0.wav\n"
                             b"esc50:5-1099-A-9.wav,esc50,5-1099-A-9.wav\n")
    err = result.stderr.decode("utf-8")
    assert "esc50: 5 clips, 3 dropped, 2 kept" in err.splitlines()
    assert [(e["stage"], e["event"]) for e in _events(err)] == [("clean-manifest", "start"), ("clean-manifest", "done")]


def test_clean_manifest_rows_are_the_store_s_own(capsys):
    _, out, _ = _run(capsys, "clean-manifest", "--eval", "esc50", "--train", *TRAIN)
    assert _rows(out) == KEPT
    assert all(row["uid"] == f"{row['split']}:{row['clip_id']}" for row in _rows(out))


def test_train_splits_separated_by_spaces_commas_or_repeats(capsys):
    outs = [_run(capsys, "clean-manifest", "--eval", "esc50", *train)[1]
            for train in (["--train", "fsd50k_train", "wavcaps_fs"], ["--train", "fsd50k_train,wavcaps_fs"],
                          ["--train", "fsd50k_train", "--train", "wavcaps_fs"])]
    assert outs[0] == outs[1] == outs[2] and len(_rows(outs[0])) == 2


def test_clean_manifest_nothing_dropped(capsys):
    code, out, err = _run(capsys, "clean-manifest", "--eval", "esc50", "--train", "clotho_dev")
    assert code == 0 and len(_rows(out)) == 5
    assert "esc50: 5 clips, 0 dropped, 5 kept" in err.splitlines()


def test_clean_manifest_youtube_says_video_level(capsys):
    code, out, err = _run(capsys, "clean-manifest", "--eval", "audioset_eval", "--train", "wavcaps_as", "vggsound_train")
    assert code == 0
    assert [row["uid"] for row in _rows(out)] == ["audioset_eval:fixtureVidD_20"]
    assert "audioset_eval: 3 clips, 2 dropped, 1 kept" in err.splitlines()
    assert "same video" in err and "exposure, not effect" in err


def test_clean_manifest_says_when_the_store_holds_only_part_of_a_split(capsys):
    """The store keeps a YouTube training clip only when its video sits in two or more splits."""
    size, uids = _split("audioset_unbalanced")
    assert (size, len(uids)) == (2, 1)
    code, out, err = _run(capsys, "clean-manifest", "--eval", "audioset_unbalanced", "--train", "wavcaps_as")
    assert code == 0 and [row["uid"] for row in _rows(out)] == ["audioset_unbalanced:fixtureVidC_0"]
    assert "audioset_unbalanced: 2 clips, 0 dropped, 1 kept" in err.splitlines()
    assert "1 more clip of audioset_unbalanced is not in the store" in err


def test_clean_manifest_logs_counts_and_no_clip(capsys):
    _, _, err = _run(capsys, "clean-manifest", "--eval", "esc50", "--train", *TRAIN)
    start, done = _events(err)
    assert (start["event"], done["event"]) == ("start", "done") and start["run_id"] == done["run_id"]
    assert (done["clips"], done["dropped"], done["kept"]) == (5, 3, 2)
    assert "1005" not in json.dumps([start, done])   # counts and split names, never a clip


# audit-manifest

def test_audit_manifest_reports_a_clip_that_is_still_affected(capsys, tmp_path):
    listed = _write(tmp_path / "m.csv", "uid,split,clip_id\n"
                                        "esc50:3-1003-A-5.wav,esc50,3-1003-A-5.wav\n"
                                        "esc50:5-1099-A-9.wav,esc50,5-1099-A-9.wav\n")
    code, out, err = _run(capsys, "audit-manifest", str(listed), "--train", *TRAIN)
    assert code == 0   # the audit ran; the count does not change the exit code
    lines = out.splitlines()
    assert lines[0] == "esc50: 1 of 2 listed clips (50.0%) share a source with a clip of fsd50k_train or wavcaps_fs."
    assert lines[1].split() == ["eval_uid", "source_kind", "source_id", "train_split"]   # query 07's columns, no more
    assert lines[2].split() == ["esc50:3-1003-A-5.wav", "recording", "1003", "wavcaps_fs"]
    assert "5-1099-A-9" not in out and "exposure, not effect" in out
    events = _events(err)
    assert [(e["stage"], e["event"]) for e in events] == [("audit-manifest", "start"), ("audit-manifest", "done")]
    assert events[1]["affected"] == {"esc50": 1} and events[1]["listed"] == 2
    assert "1003-A-5" not in json.dumps(events)


def test_audit_manifest_lists_what_query_07_returns(capsys, tmp_path):
    """The whole split as a manifest: every row of query 07, one per clip, source and training split."""
    _, uids = _split("esc50")
    listed = _write(tmp_path / "all.csv", "uid\n" + "".join(f"{uid}\n" for uid in sorted(uids)))
    code, out, _ = _run(capsys, "audit-manifest", str(listed), "--train", *TRAIN)
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith("esc50: 3 of 5 listed clips (60.0%)")
    printed = {tuple(line.split()) for line in lines[2:7]}
    assert printed == {(r["eval_uid"], r["source_kind"], r["source_id"], r["train_split"]) for r in _query_07("esc50", TRAIN)}
    assert len(printed) == 5


def test_audit_manifest_one_line_for_each_split_in_the_file(capsys, tmp_path):
    listed = _write(tmp_path / "two.csv", "uid\nesc50:4-1005-A-0.wav\naudioset_eval:fixtureVidA_30\n"
                                          "audioset_eval:fixtureVidD_20\nesc50:4-1005-A-0.wav\n")
    code, out, _ = _run(capsys, "audit-manifest", str(listed), "--train", "fsd50k_train", "wavcaps_as")
    assert code == 0
    assert "audioset_eval: 1 of 2 listed clips (50.0%) share a source with a clip of fsd50k_train or wavcaps_as." in out
    assert "esc50: 0 of 1 listed clips (0.0%) share a source with a clip of fsd50k_train or wavcaps_as." in out   # a repeat counts once
    assert any(line.split() == ["audioset_eval:fixtureVidA_30", "video", "fixtureVidA", "wavcaps_as"]
               for line in out.splitlines())
    assert "same video" in out


@pytest.mark.parametrize("encode", [
    lambda text: codecs.BOM_UTF16_LE + text.encode("utf-16-le"),   # `>` in Windows PowerShell 5.1
    lambda text: codecs.BOM_UTF16_BE + text.encode("utf-16-be"),
    lambda text: codecs.BOM_UTF8 + text.encode("utf-8"),
    lambda text: text.encode("utf-8"),
], ids=["utf-16-le-bom", "utf-16-be-bom", "utf-8-bom", "utf-8"])
@pytest.mark.parametrize("newline", ["\r\n", "\n"], ids=["crlf", "lf"])
def test_audit_manifest_reads_utf_16_and_utf_8(capsys, tmp_path, encode, newline):
    text = newline.join(["uid,split,clip_id", "esc50:4-1005-A-0.wav,esc50,4-1005-A-0.wav",
                         "esc50:5-1099-A-9.wav,esc50,5-1099-A-9.wav", ""])
    listed = tmp_path / "ps.csv"
    listed.write_bytes(encode(text))
    code, out, _ = _run(capsys, "audit-manifest", str(listed), "--train", *TRAIN)
    assert code == 0 and out.splitlines()[0] == ZERO


def test_audit_manifest_needs_only_the_uid_column(capsys, tmp_path):
    listed = _write(tmp_path / "uids.csv", "note, UID \nfirst, esc50:4-1005-A-0.wav \n\nsecond,esc50:5-1099-A-9.wav\n")
    code, out, _ = _run(capsys, "audit-manifest", str(listed), "--train", *TRAIN)
    assert code == 0 and out.splitlines()[0] == ZERO


def test_read_uids_keeps_a_quoted_comma_and_drops_repeats(tmp_path):
    """Clotho file names hold commas; the csv module quotes them and reads them back whole."""
    rows = [{"uid": "clotho_eval:rain, heavy.wav", "split": "clotho_eval", "clip_id": "rain, heavy.wav"}]
    path = tmp_path / "quoted.csv"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        manifest.write_csv(rows * 2, handle)
    assert path.read_text(encoding="utf-8").splitlines()[1] == '"clotho_eval:rain, heavy.wav",clotho_eval,"rain, heavy.wav"'
    assert manifest.read_uids(path) == ["clotho_eval:rain, heavy.wav"]


# Bad input: one clear line and exit code 2

def test_unknown_splits_name_the_valid_ones(capsys, tmp_path):
    listed = _write(tmp_path / "m.csv", "uid\nesc50:4-1005-A-0.wav\n")
    for argv in (["clean-manifest", "--eval", "esc5O", "--train", "fsd50k_train"],
                 ["clean-manifest", "--eval", "esc50", "--train", "fsd50k_train", "nope"],
                 ["audit-manifest", str(listed), "--train", "nope"]):
        line = _refused(capsys, *argv)
        assert "unknown split" in line and all(name in line for name in SPLITS)


def test_a_split_is_never_audited_against_itself(capsys, tmp_path):
    line = _refused(capsys, "clean-manifest", "--eval", "esc50", "--train", "fsd50k_train", "esc50")
    assert "--train names esc50" in line and "never audited against itself" in line
    listed = _write(tmp_path / "m.csv", "uid\nesc50:4-1005-A-0.wav\nfsd50k_train:1004\n")
    line = _refused(capsys, "audit-manifest", str(listed), "--train", "fsd50k_train", "wavcaps_fs")
    assert "fsd50k_train" in line and "never audited against itself" in line


def test_a_manifest_with_no_uid_column(capsys, tmp_path):
    for text in ("clip,split\n4-1005-A-0.wav,esc50\n", "esc50:4-1005-A-0.wav\nesc50:5-1099-A-9.wav\n"):
        line = _refused(capsys, "audit-manifest", str(_write(tmp_path / "m.csv", text)), "--train", *TRAIN)
        assert "no uid column" in line and "m.csv" in line


def test_uids_the_store_does_not_hold_are_counted_and_named(capsys, tmp_path):
    text = "uid\nesc50:4-1005-A-0.wav\n" + "".join(f"esc50:not-there-{n}.wav\n" for n in range(5)) + "nosplit\nesc5O:x\n"
    line = _refused(capsys, "audit-manifest", str(_write(tmp_path / "m.csv", text)), "--train", *TRAIN)
    assert "the store does not hold 7 of the 8 uids" in line
    assert line.endswith("esc50:not-there-0.wav, esc50:not-there-1.wav, esc50:not-there-2.wav and 4 more")
    assert "not-there-3" not in line   # the first few, not all of them


def test_a_refused_manifest_leaves_a_log_line_with_counts_only(capsys, tmp_path):
    listed = _write(tmp_path / "m.csv", "uid\nesc50:4-1005-A-0.wav\nesc50:not-there.wav\n")
    with pytest.raises(SystemExit):
        cli.main(["audit-manifest", str(listed), "--train", *TRAIN, "--store", str(FIXTURE)])
    events = _events(capsys.readouterr().err)
    assert [(e["event"], e.get("reason")) for e in events] == [("start", None), ("refused", "unknown_uids")]
    assert events[1]["missing"] == 1 and "not-there" not in json.dumps(events)


def test_an_empty_manifest(capsys, tmp_path):
    for text in ("", "uid,split,clip_id\n", "uid\n\n \n"):
        line = _refused(capsys, "audit-manifest", str(_write(tmp_path / "m.csv", text)), "--train", *TRAIN)
        assert "lists no clips" in line


def test_a_manifest_that_is_missing_or_not_text(capsys, tmp_path):
    line = _refused(capsys, "audit-manifest", str(tmp_path / "absent.csv"), "--train", *TRAIN)
    assert "absent.csv does not exist" in line
    binary = tmp_path / "m.csv"
    binary.write_bytes(b"uid\n\xff\xfe\xfd\x00\x80\n")
    line = _refused(capsys, "audit-manifest", str(binary), "--train", *TRAIN)
    assert "UTF-8 or UTF-16" in line


def test_a_missing_store_exits_1_like_the_other_commands(capsys, tmp_path):
    listed = _write(tmp_path / "m.csv", "uid\nesc50:4-1005-A-0.wav\n")
    assert cli.main(["clean-manifest", "--eval", "esc50", "--train", "fsd50k_train", "--store", "missing.rl"]) == 1
    assert cli.main(["audit-manifest", str(listed), "--train", "fsd50k_train", "--store", "missing.rl"]) == 1
    assert capsys.readouterr().err.count("missing.rl does not exist") == 2
