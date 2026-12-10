"""Every surface a judge or an agent uses answers the same questions the same way, on one store, at once.

One `relate serve` hosts the HTTP Query API, MCP (streamable HTTP) and Bolt on free loopback ports, read-only, with
a password made for this run and never printed. Beside it, the relate CLI and relate-db (Python) open the same
store read-only. The reference answers come from relate-db before the server starts.

The store defaults to fixtures/tiny.rl; `pytest -m live --store build/crosstalk.rl tests/test_surfaces.py` runs it on
the real store (B10). The CLI needs --read-only: a plain open asks for the writer lease, which `serve` holds.
"""
import base64
import json
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from crosstalk.store import open_store, relate_bin, relate_env

pytestmark = pytest.mark.live

USER = "crosstalk"
# (name, statement, parameters, column): each surface must return the same single value
QUESTIONS = [
    ("nodes", "MATCH (n) RETURN count(n) AS n", {}, "n"),
    ("relationships", "MATCH ()-[r]->() RETURN count(r) AS n", {}, "n"),
    ("clips", "MATCH (c:Clip) RETURN count(c) AS n", {}, "n"),
    ("split_size", "MATCH (s:Split) WHERE s.name = $split RETURN s.size AS n", {"split": "esc50"}, "n"),
    ("cut_from", "MATCH (:Clip)-[:CUT_FROM]->(r:Recording) RETURN count(DISTINCT r) AS n", {}, "n"),
]
WRITE = "CREATE (:SurfaceTestWrite) RETURN 1 AS n"
START_SECONDS = 60


def _free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


@pytest.fixture(scope="module")
def store(request) -> Path:
    """The --store option of tests/conftest.py, read here because its store_path fixture is function-scoped."""
    path = Path(request.config.getoption("--store")).resolve()
    if not path.exists():
        pytest.skip(f"{path} does not exist")
    return path


@pytest.fixture(scope="module")
def expected(store) -> dict[str, object]:
    conn = open_store(store)
    try:
        return {name: conn.execute(statement, params).fetchall()[0][column]
                for name, statement, params, column in QUESTIONS}
    finally:
        conn.close()


@pytest.fixture(scope="module")
def served(store, expected, tmp_path_factory):
    http, mcp, bolt = _free_ports(3)
    password = secrets.token_urlsafe(18)
    log_path = tmp_path_factory.mktemp("serve") / "serve.log"
    with open(log_path, "wb") as log:
        process = subprocess.Popen(
            [str(relate_bin()), "serve", "--database", str(store), "--read-only", "--http", str(http),
             "--mcp", str(mcp), "--bolt", str(bolt), "--auth", f"{USER}:{password}"],
            stdout=log, stderr=subprocess.STDOUT, env=relate_env())
    try:
        deadline = time.monotonic() + START_SECONDS
        while True:
            if process.poll() is not None:
                pytest.fail(f"relate serve exited with {process.returncode}: {log_path.read_text(errors='replace')}")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{http}/", timeout=2).close()
                break
            except OSError:
                if time.monotonic() > deadline:
                    pytest.fail(f"relate serve did not answer within {START_SECONDS} s")
                time.sleep(0.25)
        yield {"http": http, "mcp": mcp, "bolt": bolt, "password": password}
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    assert password not in log_path.read_text(errors="replace"), "serve printed the password"
    assert not list(store.parent.glob("*.auth-token")), "serve wrote an auth token beside the store"


# One client per surface. Each takes (served, statement, params) and returns the row dicts.

def _post(url: str, body: dict, password: str | None, accept: str = "application/json") -> dict:
    headers = {"Content-Type": "application/json", "Accept": accept}
    if password is not None:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{USER}:{password}".encode()).decode()
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def http_rows(served: dict, statement: str, params: dict) -> list[dict]:
    body = _post(f"http://127.0.0.1:{served['http']}/db/neo4j/query/v2",
                 {"statement": statement, "parameters": params}, served["password"])
    fields = body["data"]["fields"]
    return [dict(zip(fields, values)) for values in body["data"]["values"]]


def _mcp_call(served: dict, statement: str, params: dict, request_id: int = 1) -> dict:
    body = _post(f"http://127.0.0.1:{served['mcp']}/mcp",
                 {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                  "params": {"name": "read_cypher", "arguments": {"statement": statement, "parameters": params}}},
                 served["password"], accept="application/json, text/event-stream")
    return body["result"]


def mcp_rows(served: dict, statement: str, params: dict) -> list[dict]:
    result = _mcp_call(served, statement, params)
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])["rows"]


def bolt_rows(served: dict, statement: str, params: dict) -> list[dict]:
    from neo4j import GraphDatabase

    with GraphDatabase.driver(f"bolt://127.0.0.1:{served['bolt']}", auth=(USER, served["password"])) as driver:
        with driver.session() as session:
            return [record.data() for record in session.run(statement, params)]


def cli_rows(store: Path, statement: str, params: dict) -> list[dict]:
    command = [str(relate_bin()), "query", "--database", str(store), "--read-only", "--json"]
    for name, value in params.items():
        command += ["--param", f"{name}={json.dumps(value)}"]
    result = subprocess.run(command + [statement], env=relate_env(), capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["data"]


def python_rows(store: Path, statement: str, params: dict) -> list[dict]:
    conn = open_store(store)
    try:
        return conn.execute(statement, params).fetchall()
    finally:
        conn.close()


def _value(rows: list[dict], column: str) -> object:
    assert len(rows) == 1, rows
    return rows[0][column]


@pytest.mark.parametrize("surface", ["http", "mcp", "bolt", "cli", "python"])
def test_each_surface_matches_relate_db(surface, served, store, expected):
    for name, statement, params, column in QUESTIONS:
        if surface in ("cli", "python"):
            rows = {"cli": cli_rows, "python": python_rows}[surface](store, statement, params)
        else:
            rows = {"http": http_rows, "mcp": mcp_rows, "bolt": bolt_rows}[surface](served, statement, params)
        assert _value(rows, column) == expected[name], (surface, name)


def test_all_surfaces_at_once(served, store, expected):
    """The end-of-build gate: MCP, Bolt and a CLI query on one store at the same time, plus HTTP and Python."""
    clients = {
        "http": lambda s, p: http_rows(served, s, p),
        "mcp": lambda s, p: mcp_rows(served, s, p),
        "bolt": lambda s, p: bolt_rows(served, s, p),
        "cli": lambda s, p: cli_rows(store, s, p),
        "python": lambda s, p: python_rows(store, s, p),
    }
    jobs = [(surface, question) for question in QUESTIONS for surface in clients] * 2
    with ThreadPoolExecutor(max_workers=len(clients) * 2) as pool:
        futures = [(surface, question, pool.submit(clients[surface], question[1], question[2]))
                   for surface, question in jobs]
        for surface, (name, _, _, column), future in futures:
            assert _value(future.result(timeout=120), column) == expected[name], (surface, name)


def test_mcp_lists_only_read_tools(served):
    body = _post(f"http://127.0.0.1:{served['mcp']}/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                 served["password"], accept="application/json, text/event-stream")
    tools = {tool["name"]: tool for tool in body["result"]["tools"]}
    assert "read_cypher" in tools
    assert all(tool.get("annotations", {}).get("readOnlyHint") for tool in tools.values()), tools


def test_writes_fail_on_every_served_surface(served, store, expected):
    assert _mcp_call(served, WRITE, {}, request_id=2)["isError"]
    with pytest.raises(urllib.error.HTTPError):
        http_rows(served, WRITE, {})
    from neo4j.exceptions import Neo4jError

    with pytest.raises(Neo4jError):
        bolt_rows(served, WRITE, {})
    assert _value(python_rows(store, QUESTIONS[0][1], {}), "n") == expected["nodes"]


def test_served_surfaces_refuse_a_wrong_password(served):
    wrong = dict(served, password=served["password"] + "x")
    for call in (lambda: http_rows(wrong, "RETURN 1 AS n", {}), lambda: mcp_rows(wrong, "RETURN 1 AS n", {})):
        with pytest.raises(urllib.error.HTTPError) as error:
            call()
        assert error.value.code == 401
    from neo4j.exceptions import AuthError

    with pytest.raises(AuthError):
        bolt_rows(wrong, "RETURN 1 AS n", {})
