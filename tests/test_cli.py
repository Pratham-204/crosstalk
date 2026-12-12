import base64
import csv
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from crosstalk import cli
from crosstalk.store import REPO_ROOT, RelateNotInstalled, open_store, relate_bin

FIXTURE = REPO_ROOT / "fixtures" / "tiny.rl"
ROWS = REPO_ROOT / "fixtures" / "tiny" / "rows"
ESC50_SIZE = "MATCH (s:Split) WHERE s.name = $n RETURN s.size AS size"


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


def _crosstalk(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "crosstalk.cli", *args], capture_output=True, text=True,
                          timeout=120, **kwargs)


# The frame

def test_usage_lists_every_command(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    for command in ("fetch", "build", "check", "serve", "query", "audit", "explain", "model"):
        assert f"  {command}" in out


def test_no_command_and_unknown_command_exit_2(capsys):
    assert cli.main([]) == 2
    assert cli.main(["frobnicate"]) == 2
    assert "unknown command 'frobnicate'" in capsys.readouterr().err


def test_version(capsys):
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.startswith("crosstalk 0.")


def test_console_script_is_this_module():
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'crosstalk = "crosstalk.cli:main"' in text


@pytest.mark.parametrize("command,module", [("fetch", "crosstalk.fetch"), ("build", "crosstalk.build"),
                                            ("check", "crosstalk.check")])
def test_forwards_arguments_unchanged(command, module, monkeypatch):
    import importlib

    seen = []
    monkeypatch.setattr(importlib.import_module(module), "main", lambda argv: seen.append(argv) or 7)
    assert cli.main([command, "--store", "x.rl", "--only", "a,b"]) == 7
    assert seen == [["--store", "x.rl", "--only", "a,b"]]


def test_build_through_the_cli(tmp_path):
    out = tmp_path / "tiny.rl"
    assert cli.main(["build", "--rows", str(ROWS), "--out", str(out)]) == 0
    conn = open_store(out)
    try:
        assert conn.execute("MATCH (n) RETURN count(n) AS n").fetchall()[0]["n"] == 59
    finally:
        conn.close()


def test_missing_relate_names_the_install_command(monkeypatch, capsys):
    def missing():
        raise RelateNotInstalled("relate is not installed in .relate/bin. Run: bash scripts/install-relate.sh")

    monkeypatch.setattr(cli, "relate_bin", missing)
    assert cli.main(["query", "RETURN 1", "--store", str(FIXTURE)]) == 1
    assert "bash scripts/install-relate.sh" in capsys.readouterr().err


# query

def test_query_reads_the_store():
    result = _crosstalk("query", ESC50_SIZE, "--store", str(FIXTURE), "--param", "n=esc50", "--format", "json")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["data"] == [{"size": 5}]


def test_query_always_opens_read_only(monkeypatch):
    calls = []
    monkeypatch.setattr(cli.subprocess, "run", lambda command, **_: calls.append(command) or subprocess.CompletedProcess(command, 0))
    assert cli.main(["query", "RETURN 1", "--store", str(FIXTURE), "--param", "a=1"]) == 0
    command = calls[0]
    assert command[0] == str(relate_bin()) and command[1] == "query" and "--read-only" in command
    assert command[command.index("--param") + 1] == "a=1" and command[-1] == "RETURN 1"


def test_query_rejects_a_bad_param_and_a_missing_store(capsys):
    with pytest.raises(SystemExit):
        cli.main(["query", "RETURN 1", "--store", str(FIXTURE), "--param", "novalue"])
    assert cli.main(["query", "RETURN 1", "--store", "missing.rl"]) == 1
    assert "missing.rl does not exist" in capsys.readouterr().err


# serve, without a server

def test_serve_command_is_read_only_loopback_and_carries_no_credential():
    command = cli.serve_command(FIXTURE, "7474", "off", "8000")
    assert command[:5] == [str(relate_bin()), "serve", "--database", str(FIXTURE), "--read-only"]
    assert command[5:] == ["--http", "7474", "--mcp", "8000"]
    assert "--auth" not in command and "--host" not in command


def test_serve_defaults_and_stdio():
    parse = cli._serve_parser().parse_args
    assert cli._surfaces(parse([])) == {"http": "7474", "bolt": "7687", "mcp": "8000"}
    assert cli._surfaces(parse(["--mcp", "stdio"])) == {"http": "off", "bolt": "off", "mcp": "stdio"}
    assert cli._surfaces(parse(["--mcp", "stdio", "--http", "9000"])) == {"http": "9000", "bolt": "off", "mcp": "stdio"}
    with pytest.raises(SystemExit):
        parse(["--http", "stdio"])
    with pytest.raises(SystemExit):
        parse(["--bolt", "70000"])


def test_serve_refuses_all_off_and_a_missing_store(capsys):
    with pytest.raises(SystemExit):
        cli.main(["serve", "--store", str(FIXTURE), "--http", "off", "--bolt", "off", "--mcp", "off"])
    assert cli.main(["serve", "--store", "missing.rl"]) == 1
    assert "crosstalk build" in capsys.readouterr().err


def test_serve_mcp_over_stdio():
    """What an MCP host (B10's .mcp.json) runs: JSON-RPC on stdin and stdout, logs on stderr only."""
    process = subprocess.Popen([sys.executable, "-m", "crosstalk.cli", "serve", "--store", str(FIXTURE), "--mcp", "stdio"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "read_cypher", "arguments": {"statement": ESC50_SIZE, "parameters": {"n": "esc50"}}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "read_cypher", "arguments": {"statement": "CREATE (:X) RETURN 1 AS n"}}},
    ]
    out, err = process.communicate("".join(json.dumps(message) + "\n" for message in messages), timeout=120)
    assert process.returncode == 0, err
    replies = {reply["id"]: reply for reply in map(json.loads, out.splitlines())}  # every stdout line is JSON-RPC
    assert replies[1]["result"]["serverInfo"]["name"] == "relate-mcp"
    assert json.loads(replies[2]["result"]["content"][0]["text"])["rows"] == [{"size": 5}]
    assert replies[3]["result"]["isError"]
    events = [json.loads(line)["event"] for line in err.splitlines() if line.startswith('{"ts"')]
    assert events == ["start", "stop"]


# serve, live: the three network surfaces, then a clean stop

def _free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    for sock in sockets:
        sock.bind(("127.0.0.1", 0))
    ports = [sock.getsockname()[1] for sock in sockets]
    for sock in sockets:
        sock.close()
    return ports


def _port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


@pytest.mark.live
def test_serve_hosts_three_surfaces_and_stops_cleanly(tmp_path):
    conn = open_store(FIXTURE)  # the reference count comes from relate-db: the fixture grows as build steps land
    try:
        nodes = conn.execute("MATCH (n) RETURN count(n) AS n").fetchall()[0]["n"]
    finally:
        conn.close()
    http, bolt, mcp = _free_ports(3)
    password = secrets.token_urlsafe(18)
    env = {**os.environ, "RELATE_AUTH": f"crosstalk:{password}"}
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    with open(tmp_path / "serve.err", "w+") as err:
        process = subprocess.Popen(
            [sys.executable, "-m", "crosstalk.cli", "serve", "--store", str(FIXTURE), "--http", str(http),
             "--bolt", str(bolt), "--mcp", str(mcp)],
            stdout=err, stderr=err, env=env, cwd=tmp_path, creationflags=flags)
        try:
            deadline = time.monotonic() + 60
            while not all(_port_open(port) for port in (http, bolt, mcp)):
                assert process.poll() is None, (tmp_path / "serve.err").read_text()
                assert time.monotonic() < deadline, "serve did not open its ports within 60 s"
                time.sleep(0.25)
            token = base64.b64encode(f"crosstalk:{password}".encode()).decode()
            request = urllib.request.Request(
                f"http://127.0.0.1:{http}/db/neo4j/query/v2", method="POST",
                data=json.dumps({"statement": "MATCH (n) RETURN count(n) AS n"}).encode(),
                headers={"Content-Type": "application/json", "Authorization": f"Basic {token}"})
            with urllib.request.urlopen(request, timeout=30) as response:
                assert json.loads(response.read())["data"]["values"] == [[nodes]]
            from neo4j import GraphDatabase

            with GraphDatabase.driver(f"bolt://127.0.0.1:{bolt}", auth=("crosstalk", password)) as driver:
                with driver.session() as session:
                    assert session.run("MATCH (c:Clip) RETURN count(c) AS n").single()["n"] == 24
            beside = _crosstalk("query", ESC50_SIZE, "--store", str(FIXTURE), "--param", "n=esc50", "--format", "json")
            assert json.loads(beside.stdout)["data"] == [{"size": 5}], beside.stderr
        finally:
            if os.name == "nt":
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                process.terminate()
            code = process.wait(timeout=30)
        err.seek(0)
        log = err.read()
    deadline = time.monotonic() + 15
    while any(_port_open(port) for port in (http, bolt, mcp)) and time.monotonic() < deadline:
        time.sleep(0.25)
    assert not any(_port_open(port) for port in (http, bolt, mcp)), "relate kept serving after crosstalk serve stopped"
    assert password not in log
    events = [json.loads(line)["event"] for line in log.splitlines() if line.startswith('{"ts"')]
    assert events == ["start", "stop"], log
    assert code is not None
    assert not list(FIXTURE.parent.glob("*.auth-token"))


# audit and explain, on the fixture store (the counts match tests/test_queries.py)

FORBIDDEN = ("same clip", "cheat", "inflat", "leak")


def _run(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    for word in FORBIDDEN:
        assert word not in captured.out.lower(), word
    return code, captured.out, captured.err


def test_usage_lists_audit_and_explain(capsys):
    cli.main(["--help"])
    out = capsys.readouterr().out
    assert "  audit" in out and "  explain" in out


def test_audit_counts_each_affected_clip_once(capsys):
    code, out, _ = _run(capsys, "audit", "--eval", "esc50", "--train", "fsd50k_train,wavcaps_fs",
                        "--store", str(FIXTURE))
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "esc50: 3 of 5 clips (60.0%) share a source with a clip of fsd50k_train or wavcaps_fs."
    assert lines[1].split() == ["fsd50k_train", "2", "clips"] and lines[2].split() == ["wavcaps_fs", "3", "clips"]
    assert "exposure, not effect" in out and "same video" not in out


def test_audit_json_and_manifest_csv(capsys, tmp_path):
    out_csv = tmp_path / "m" / "manifest.csv"
    code, out, _ = _run(capsys, "audit", "--eval", "esc50", "--train", "fsd50k_train", "--train", "wavcaps_fs",
                        "--out", str(out_csv), "--json", "--store", str(FIXTURE))
    assert code == 0
    result = json.loads(out)
    assert (result["affected"], result["of"]) == (3, 5)
    assert result["by_train_split"] == {"fsd50k_train": 2, "wavcaps_fs": 3}
    with open(out_csv, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == result["manifest"] and len(rows) == 5
    assert {(row["eval_uid"], row["source_id"], row["train_split"]) for row in rows} == {
        ("esc50:1-1001-A-0.wav", "1001", "fsd50k_train"), ("esc50:2-1001-B-0.wav", "1001", "fsd50k_train"),
        ("esc50:1-1001-A-0.wav", "1001", "wavcaps_fs"), ("esc50:2-1001-B-0.wav", "1001", "wavcaps_fs"),
        ("esc50:3-1003-A-5.wav", "1003", "wavcaps_fs"),
    }


def test_audit_a_clip_list(capsys, tmp_path):
    clips = tmp_path / "clips.txt"
    clips.write_text("# my eval subset\nesc50:3-1003-A-5.wav\n5-1099-A-9.wav\nesc50:not-there.wav\n3-1003-A-5.wav\n",
                     encoding="utf-8")
    code, out, _ = _run(capsys, "audit", "--eval", "esc50", "--train", "fsd50k_train,wavcaps_fs",
                        "--clips", str(clips), "--json", "--store", str(FIXTURE))
    assert code == 0
    result = json.loads(out)
    assert (result["affected"], result["of"]) == (1, 3)   # bare ids get the split prefix; repeats count once
    assert result["not_in_store"] == ["esc50:not-there.wav"]
    code, out, _ = _run(capsys, "audit", "--eval", "esc50", "--train", "fsd50k_train,wavcaps_fs",
                        "--clips", str(clips), "--store", str(FIXTURE))
    assert out.startswith("esc50: 1 of 3 listed clips (33.3%)") and "1 listed clips are not in esc50" in out


def test_audit_youtube_says_video_level(capsys):
    code, out, _ = _run(capsys, "audit", "--eval", "audioset_eval", "--train", "wavcaps_as,vggsound_train",
                        "--store", str(FIXTURE))
    assert code == 0
    assert out.startswith("audioset_eval: 2 of 3 clips (66.7%)")
    assert "same video" in out and "1 clip\n" in out


def test_audit_nothing_affected(capsys):
    code, out, _ = _run(capsys, "audit", "--eval", "esc50", "--train", "clotho_dev", "--store", str(FIXTURE))
    assert code == 0 and out.startswith("esc50: 0 of 5 clips (0.0%)") and "--out" not in out


def test_audit_refuses_bad_arguments(capsys, tmp_path):
    for argv in (["--eval", "esc5O", "--train", "fsd50k_train"], ["--eval", "esc50", "--train", "nope"],
                 ["--eval", "esc50", "--train", "fsd50k_train,esc50"]):
        with pytest.raises(SystemExit):
            cli.main(["audit", *argv, "--store", str(FIXTURE)])
    empty = tmp_path / "empty.txt"
    empty.write_text("# nothing\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(["audit", "--eval", "esc50", "--train", "fsd50k_train", "--clips", str(empty), "--store", str(FIXTURE)])
    assert cli.main(["audit", "--eval", "esc50", "--train", "fsd50k_train", "--store", "missing.rl"]) == 1


def test_explain_a_shared_recording(capsys):
    code, out, _ = _run(capsys, "explain", "esc50:1-1001-A-0.wav", "--store", str(FIXTURE))
    assert code == 0
    assert out.splitlines()[:6] == [
        "esc50:1-1001-A-0.wav (esc50, benchmark) is cut from Freesound recording 1001.",
        "It shares a source recording with:",
        "  fsd50k_train (training): fsd50k_train:1001",
        "    papers that say they trained on fsd50k_train: M1 (confirmed)",
        "  wavcaps_fs (training): wavcaps_fs:1001",
        "    papers that say they trained on wavcaps_fs: M1 (confirmed), M2 (confirmed)",
    ]
    assert "exposure, not effect" in out


def test_explain_a_shared_video(capsys):
    code, out, _ = _run(capsys, "explain", "audioset_eval:fixtureVidA_30", "--store", str(FIXTURE))
    assert code == 0
    assert out.splitlines()[:3] == [
        "audioset_eval:fixtureVidA_30 (audioset_eval, benchmark) is cut from YouTube video fixtureVidA.",
        "It comes from the same YouTube video as:",
        "  wavcaps_as (training): wavcaps_as:YfixtureVidA.wav",
    ]


def test_explain_no_path_and_json(capsys):
    code, out, _ = _run(capsys, "explain", "esc50:5-1099-A-9.wav", "--store", str(FIXTURE))
    assert code == 0 and out.splitlines()[-2] == "No clip of another split shares that source."
    code, out, _ = _run(capsys, "explain", "esc50:1-1001-A-0.wav", "--json", "--store", str(FIXTURE))
    rows = json.loads(out)
    assert {row["train_split"] for row in rows} == {"fsd50k_train", "wavcaps_fs"}


def test_explain_unknown_and_malformed_uids(capsys):
    code, _, err = _run(capsys, "explain", "esc50:no-such-clip.wav", "--store", str(FIXTURE))
    assert code == 1 and "is not in this store." in err and "YouTube" not in err
    code, _, err = _run(capsys, "explain", "audioset_unbalanced:abc_0", "--store", str(FIXTURE))
    assert code == 1 and "two or more splits" in err
    for bad in ("1-1001-A-0.wav", "esc5O:1-1001-A-0.wav"):
        with pytest.raises(SystemExit):
            cli.main(["explain", bad, "--store", str(FIXTURE)])


# model

def test_model_one_model(capsys):
    code, out, _ = _run(capsys, "model", "m1", "--store", str(FIXTURE))   # names match without regard to case
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "M1"
    assert ("esc50: 2 of 5 clips (40.0%) through confirmed whole splits, 3 (60.0%) through all stated splits."
            in lines)
    assert "us8k: 1 of 1 clips (100.0%) through confirmed whole splits and all stated splits alike." in lines
    assert any(line.split()[:4] == ["line", "3", "wavcaps_fs", "3"] and line.endswith("all stated splits only")
               for line in lines)
    assert "  reported accuracy 90.0 on ESC-50, the paper's own label: \"Fixture caveat: zero-shot\"" in lines
    assert any(line.startswith("Not counted: freesound_unstated. The model also trained on its own Freesound crawl")
               for line in lines)
    assert "exposure, not effect" in out


def test_model_notes_and_successor_label(capsys):
    code, out, _ = _run(capsys, "model", "M2", "--store", str(FIXTURE))
    assert code == 0
    assert "clotho_eval                0  confirmed, full, audio and captions, in the training data, per the successor paper" in out
    assert "  audioset_unbalanced: Counted on today's AudioSet lists." in out   # beside the nonzero count only
    assert "audioset_balanced, audioset_unbalanced:" not in out


def test_model_all_and_json(capsys):
    code, out, _ = _run(capsys, "model", "--store", str(FIXTURE))
    assert code == 0
    alike = "through confirmed whole splits and all stated splits alike"
    assert out.splitlines()[:4] == [
        "M1  esc50            2 of 5 clips (40.0%) through confirmed whole splits, 3 (60.0%) through all stated splits",
        f"M1  us8k             1 of 1 clips (100.0%) {alike}",
        f"M2  audiocaps_test   1 of 1 clips (100.0%) {alike}",
        f"M2  esc50            1 of 5 clips (20.0%) {alike}"]
    assert "  M3 removed overlaps with esc50" in out
    code, out, _ = _run(capsys, "model", "M1", "--json", "--store", str(FIXTURE))
    view = json.loads(out)
    assert view["model"]["name"] == "M1" and view["model"]["edges"][0]["quote"].startswith("Fixture quote")


def test_model_unknown_name_and_missing_store(capsys):
    code, _, err = _run(capsys, "model", "Nobody", "--store", str(FIXTURE))
    assert code == 1 and "Models: M1, M2" in err
    assert cli.main(["model", "--store", "missing.rl"]) == 1


def test_model_quotes_each_training_line_once(capsys):
    """The training statement sits under its models.csv line, once, so the CLI shows both quotes beside a count."""
    _, out, _ = _run(capsys, "model", "M1", "--store", str(FIXTURE))
    lines = out.splitlines()
    first = next(i for i, line in enumerate(lines) if line.split()[:3] == ["line", "2", "fsd50k_train"])
    assert lines[first + 1].strip().startswith('"Fixture quote: M1 trains on the FSD50K dev set."')
    assert out.count("Fixture quote: M1 trains on the FSD50K dev set.") == 1   # line 2 maps to train and val


def test_model_names_each_reported_setting(capsys):
    """Several numbers on one benchmark read apart by their setting, the store's REPORTS.setting."""
    _, out, _ = _run(capsys, "model", "M1", "--json", "--store", str(FIXTURE))
    entry = json.loads(out)["model"]
    esc50 = {b["benchmark"]: b for b in entry["benchmarks"]}["esc50"]
    assert [(metric["metric"], metric["setting"]) for metric in esc50["metrics"]] == [
        ("accuracy", "ESC-50"), ("mAP", "ESC-50 linear probe")]
    lines = cli._model_text(entry)
    assert '  reported accuracy 90.0 on ESC-50, the paper\'s own label: "Fixture caveat: zero-shot"' in lines
    assert "  reported mAP 55.0 on ESC-50 linear probe" in lines
    esc50["metrics"][1]["setting"] = None   # a number with no setting stands alone
    assert "  reported mAP 55.0" in cli._model_text(entry)


def test_model_logs_shown_and_unknown(capsys):
    """Plan B9: model/shown and model/unknown, each with the run id."""
    _, _, err = _run(capsys, "model", "M1", "--store", str(FIXTURE))
    events = [json.loads(line) for line in err.splitlines() if line.startswith('{"ts"')]
    assert [(e["stage"], e["event"]) for e in events] == [("model", "shown")] and events[0]["run_id"]
    _, _, err = _run(capsys, "model", "Nobody", "--store", str(FIXTURE))
    events = [json.loads(line) for line in err.splitlines() if line.startswith('{"ts"')]
    assert [(e["stage"], e["event"]) for e in events] == [("model", "unknown")] and events[0]["run_id"]
    assert "Nobody" not in err.split("crosstalk model:")[0]   # the log line carries no name typed by a user


def _events(err: str) -> list[str]:
    return [json.loads(line)["event"] for line in err.splitlines() if line.startswith('{"ts"')]


def test_audit_prints_query_and_version(capsys):
    from crosstalk.store import relate_version

    version = relate_version()
    code, out, err = _run(capsys, "audit", "--eval", "esc50", "--train", "fsd50k_train", "--store", str(FIXTURE))
    assert code == 0 and f"Counted by queries/07-audit-manifest.cypher on Relate {version}." in out.splitlines()
    assert _events(err) == ["start", "done"]
    code, out, _ = _run(capsys, "audit", "--eval", "esc50", "--train", "fsd50k_train", "--json", "--store", str(FIXTURE))
    result = json.loads(out)
    assert (result["query_file"], result["relate_version"]) == ("queries/07-audit-manifest.cypher", version)
    code, out, _ = _run(capsys, "explain", "esc50:1-1001-A-0.wav", "--store", str(FIXTURE))
    assert out.splitlines()[-1] == f"Traced by queries/03-proof-path.cypher on Relate {version}."


def test_explain_logs_each_outcome(capsys):
    for uid, outcome in (("esc50:1-1001-A-0.wav", "found"), ("esc50:5-1099-A-9.wav", "unaffected"),
                         ("esc50:no-such-clip.wav", "unknown_uid")):
        _, _, err = _run(capsys, "explain", uid, "--store", str(FIXTURE))
        assert _events(err) == ["start", outcome], uid


# Ordinary mistakes end in one line and exit 2, not a traceback.

def _logged(folder: Path) -> list[dict]:
    logs = folder / "build" / "logs"
    return [json.loads(line) for path in logs.iterdir() for line in path.read_text(encoding="utf-8").splitlines()] \
        if logs.exists() else []


def test_audit_a_missing_clips_file_is_one_line_and_exit_2(capsys, tmp_path):
    missing = tmp_path / "no-such-list.txt"
    with pytest.raises(SystemExit) as stop:
        cli.main(["audit", "--eval", "esc50", "--train", "fsd50k_train", "--clips", str(missing), "--store", str(FIXTURE)])
    assert stop.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"crosstalk audit: error: --clips: {missing}" in captured.err and "Traceback" not in captured.err
    events = [(e["stage"], e["event"], e.get("reason")) for e in _logged(tmp_path)]
    assert events == [("audit", "refused", "clips_unreadable")]
    assert str(missing) not in json.dumps(_logged(tmp_path))   # the log names no file a user wrote


@pytest.mark.parametrize("command,before", [
    ("audit", ["--eval", "esc50"]),
    ("clean-manifest", ["--eval", "esc50"]),
    ("audit-manifest", ["MANIFEST"]),
])
@pytest.mark.parametrize("train", [",", " , "])
def test_an_empty_train_is_refused_before_the_store_opens(capsys, tmp_path, command, before, train):
    listed = tmp_path / "clean.csv"
    listed.write_text("uid,split,clip_id\nesc50:1-1001-A-0.wav,esc50,1-1001-A-0.wav\n", encoding="utf-8")
    argv = [command, *(str(listed) if arg == "MANIFEST" else arg for arg in before), "--train", train,
            "--store", str(FIXTURE)]
    with pytest.raises(SystemExit) as stop:
        cli.main(argv)
    assert stop.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""   # no CSV, no count
    assert f"crosstalk {command}: error: --train: no split named. Splits: " in captured.err
    assert "Traceback" not in captured.err
    assert [(e["stage"], e["event"], e.get("reason")) for e in _logged(tmp_path)] == [(command, "refused", "no_train_split")]
