import base64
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
    for command in ("fetch", "build", "check", "serve", "query"):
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
