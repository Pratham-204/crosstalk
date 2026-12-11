"""Every surface a judge or an agent uses answers the same questions the same way, on one store, at once.

One `relate serve` hosts the HTTP Query API, MCP (streamable HTTP) and Bolt on free loopback ports, read-only, with
a password made for this run and never printed. Beside it, the relate CLI and relate-db (Python) open the same
store read-only. The reference answers come from relate-db before the server starts.

The live tests run twice: on the --store option (default fixtures/tiny.rl) and on data/crosstalk.rl, the shipped
store (B10). On the shipped store they also ask the model gate's question, and run every Cypher block in
docs/agents.md and docs/browser.md through Bolt, the surface Neo4j Browser uses, checking the count each block's
comment states. The CLI needs --read-only: a plain open asks for the writer lease, which `serve` holds.

The tests without a server check what an agent starts from: .mcp.json launches and answers on the shipped store, the
agent files point at files that exist, and serve's connection lines carry no secret.
"""
import base64
import json
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from crosstalk import cli
from crosstalk.store import REPO_ROOT, open_store, relate_bin, relate_env

USER = "crosstalk"
SHIPPED = (REPO_ROOT / "data" / "crosstalk.rl").resolve()
GATE = ("MATCH (:Split {name: 'esc50'})<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM]->(:Recording)<-[:CUT_FROM]-(:Clip)"
        "-[:IN_SPLIT]->(:Split {name: 'fsd50k_train'}) RETURN count(DISTINCT e) AS n")
DOCS = [REPO_ROOT / "docs" / "agents.md", REPO_ROOT / "docs" / "browser.md"]
AGENT_FILES = [REPO_ROOT / "AGENTS.md", REPO_ROOT / "CLAUDE.md", *DOCS]
FORBIDDEN = ("same clip", "cheat", "inflat", "leak")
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


@pytest.fixture(scope="module", params=["option", "shipped"])
def store(request) -> Path:
    """The --store option of tests/conftest.py (read here because its store_path fixture is function-scoped), then
    the shipped store. When the option names the shipped store, the second run is skipped."""
    option = Path(request.config.getoption("--store")).resolve()
    path = option if request.param == "option" else SHIPPED
    if request.param == "shipped" and option == SHIPPED:
        pytest.skip("the --store option already names the shipped store")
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


@pytest.mark.live
@pytest.mark.parametrize("surface", ["http", "mcp", "bolt", "cli", "python"])
def test_each_surface_matches_relate_db(surface, served, store, expected):
    for name, statement, params, column in QUESTIONS:
        if surface in ("cli", "python"):
            rows = {"cli": cli_rows, "python": python_rows}[surface](store, statement, params)
        else:
            rows = {"http": http_rows, "mcp": mcp_rows, "bolt": bolt_rows}[surface](served, statement, params)
        assert _value(rows, column) == expected[name], (surface, name)


@pytest.mark.live
def test_all_surfaces_at_once(served, store, expected):
    """The end-of-build gate: MCP, Bolt and a CLI query on one store at the same time, plus HTTP and Python."""
    clients = {
        "http": lambda s, p: http_rows(served, s, p),
        "mcp": lambda s, p: mcp_rows(served, s, p),
        "bolt": lambda s, p: bolt_rows(served, s, p),
        "cli": lambda s, p: cli_rows(store, s, p),
        "python": lambda s, p: python_rows(store, s, p),
    }
    # The CLI and relate-db open the store for every question: about 6 s each on the shipped store (measured), so
    # there each question goes once per surface, still all at once, with a longer wait.
    shipped = store == SHIPPED
    jobs = [(surface, question) for question in QUESTIONS for surface in clients] * (1 if shipped else 2)
    with ThreadPoolExecutor(max_workers=len(clients) * 2) as pool:
        futures = [(surface, question, pool.submit(clients[surface], question[1], question[2]))
                   for surface, question in jobs]
        for surface, (name, _, _, column), future in futures:
            assert _value(future.result(timeout=600 if shipped else 120), column) == expected[name], (surface, name)


@pytest.mark.live
def test_mcp_lists_only_read_tools(served):
    body = _post(f"http://127.0.0.1:{served['mcp']}/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                 served["password"], accept="application/json, text/event-stream")
    tools = {tool["name"]: tool for tool in body["result"]["tools"]}
    assert "read_cypher" in tools
    assert all(tool.get("annotations", {}).get("readOnlyHint") for tool in tools.values()), tools


@pytest.mark.live
def test_writes_fail_on_every_served_surface(served, store, expected):
    assert _mcp_call(served, WRITE, {}, request_id=2)["isError"]
    with pytest.raises(urllib.error.HTTPError):
        http_rows(served, WRITE, {})
    from neo4j.exceptions import Neo4jError

    with pytest.raises(Neo4jError):
        bolt_rows(served, WRITE, {})
    assert _value(python_rows(store, QUESTIONS[0][1], {}), "n") == expected["nodes"]


@pytest.mark.live
def test_served_surfaces_refuse_a_wrong_password(served):
    wrong = dict(served, password=served["password"] + "x")
    for call in (lambda: http_rows(wrong, "RETURN 1 AS n", {}), lambda: mcp_rows(wrong, "RETURN 1 AS n", {})):
        with pytest.raises(urllib.error.HTTPError) as error:
            call()
        assert error.value.code == 401
    from neo4j.exceptions import AuthError

    with pytest.raises(AuthError):
        bolt_rows(wrong, "RETURN 1 AS n", {})


# The shipped store, through every surface (B10)

def _shipped_only(store: Path) -> None:
    if store != SHIPPED:
        pytest.skip("asks about the real data, so it runs on the shipped store only")


@pytest.mark.live
def test_model_gate_on_every_surface(served, store):
    """LAION-CLAP's published 399 ESC-50 clips in FSD50K train, asked of all five surfaces of the shipped store."""
    _shipped_only(store)
    answers = {"http": http_rows(served, GATE, {}), "mcp": mcp_rows(served, GATE, {}), "bolt": bolt_rows(served, GATE, {}),
               "cli": cli_rows(store, GATE, {}), "python": python_rows(store, GATE, {})}
    assert {surface: _value(rows, "n") for surface, rows in answers.items()} == dict.fromkeys(answers, 399)


def _cypher_blocks(path: Path) -> list[tuple[str, str]]:
    """(first comment line, statement) for each ```cypher block of a doc."""
    blocks = re.findall(r"```cypher\n(.*?)```", path.read_text(encoding="utf-8"), flags=re.S)
    found = []
    for block in blocks:
        comment, _, statement = block.partition("\n")
        assert comment.startswith("// "), (path.name, block)
        found.append((comment[3:].strip(), statement.strip()))
    return found


def _check_stated(stated: str, rows: list[dict]) -> None:
    number = int(re.match(r"(\d+)", stated).group(1))
    if re.match(r"\d+\s*$", stated):        # "// 399": the one value the statement returns
        assert len(rows) == 1 and list(rows[0].values()) == [number], (stated, rows)
    else:                                    # "// 7 rows", "// 2 paths", "// 7 relationships"
        assert len(rows) == number, (stated, len(rows))


@pytest.mark.live
@pytest.mark.parametrize("doc", DOCS, ids=lambda path: path.name)
def test_doc_queries_run_through_bolt(served, store, doc):
    """What a reader pastes into Neo4j Browser or gives an agent returns what the doc says it returns."""
    _shipped_only(store)
    blocks = _cypher_blocks(doc)
    assert len(blocks) >= 4
    for stated, statement in blocks:
        _check_stated(stated, bolt_rows(served, statement, {}))


# Without a server

def _crosstalk_command() -> list[str]:
    found = shutil.which("crosstalk")
    return [found] if found else [sys.executable, "-m", "crosstalk.cli"]


def test_mcp_json_starts_the_store_over_stdio():
    """The server .mcp.json registers answers read_cypher on the shipped store and refuses a write."""
    if not SHIPPED.exists():
        pytest.skip("data/crosstalk.rl is not in this checkout")
    config = json.loads((REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    server = config["mcpServers"]["crosstalk"]
    assert server["command"] == "crosstalk"
    assert server["args"] == ["serve", "--store", "data/crosstalk.rl", "--mcp", "stdio"]
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "read_cypher", "arguments": {"statement": GATE}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "read_cypher", "arguments": {"statement": "CREATE (:X) RETURN 1 AS n"}}},
    ]
    process = subprocess.run(_crosstalk_command() + server["args"], cwd=REPO_ROOT, capture_output=True, text=True,
                             input="".join(json.dumps(m) + "\n" for m in messages), timeout=300)
    assert process.returncode == 0, process.stderr
    replies = {reply["id"]: reply for reply in map(json.loads, process.stdout.splitlines())}
    assert {tool["name"] for tool in replies[2]["result"]["tools"]} == {"read_cypher", "get_schema"}
    assert json.loads(replies[3]["result"]["content"][0]["text"])["rows"] == [{"n": 399}]
    assert replies[4]["result"]["isError"]
    assert "MCP: stdio" in process.stderr


def test_agent_files_point_at_what_exists():
    assert "@AGENTS.md" in (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for path in AGENT_FILES:
        text = path.read_text(encoding="utf-8")
        for query in re.findall(r"queries/[\w./-]+\.cypher", text):
            assert (REPO_ROOT / query).is_file(), (path.name, query)
        for name in re.findall(r"`((?:docs/)?[\w-]+\.md)`", text):
            if name != "AI_USE.md":   # B11 writes it
                assert (REPO_ROOT / name).is_file(), (path.name, name)
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "read_cypher" in agents and "get_schema" in agents and "exposure, not effect" in agents


def test_agent_files_wording():
    """The approved words appear; the words to avoid appear only in the line that lists them."""
    for path in AGENT_FILES:
        for line in path.read_text(encoding="utf-8").lower().splitlines():
            if line.startswith("never write"):
                continue
            for word in FORBIDDEN:
                assert word not in line, (path.name, word, line)
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for phrase in ("shares a source recording with", "comes from the same YouTube video as", "contamination risk"):
        assert phrase in agents, phrase


def test_serve_says_where_to_connect_and_keeps_secrets_out(monkeypatch):
    lines = cli.connection_lines(SHIPPED, {"http": "7474", "bolt": "7687", "mcp": "8000"}, "crosstalk")
    text = "\n".join(lines)
    assert "bolt://127.0.0.1:7687" in text and "http://127.0.0.1:8000/mcp" in text and "/db/neo4j/query/v2" in text
    assert "User: crosstalk" in text and str(REPO_ROOT) not in text
    stdio = "\n".join(cli.connection_lines(SHIPPED, {"http": "off", "bolt": "off", "mcp": "stdio"}, None))
    assert "MCP: stdio" in stdio and "User:" not in stdio and "Neo4j Browser" not in stdio
    token = "\n".join(cli.connection_lines(SHIPPED, {"http": "7474", "bolt": "off", "mcp": "off"}, None))
    assert "User: relate" in token and "crosstalk.rl.auth-token" in token


def test_the_default_store_is_the_shipped_one(tmp_path, monkeypatch):
    assert cli.DEFAULT_STORE == Path("data/crosstalk.rl")
    monkeypatch.chdir(tmp_path)   # an MCP host may start the server anywhere
    if SHIPPED.exists():
        assert cli._store_or_exit(cli.DEFAULT_STORE, "query") == REPO_ROOT / "data" / "crosstalk.rl"


def test_audit_and_explain_find_the_default_store_from_elsewhere(tmp_path, monkeypatch, capsys):
    """audit and explain open the store the repo-root lookup found, as serve and query do, not the relative default."""
    root = tmp_path / "repo"
    (root / "data").mkdir(parents=True)
    shutil.copyfile(REPO_ROOT / "fixtures" / "tiny.rl", root / cli.DEFAULT_STORE)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(cli, "REPO_ROOT", root)
    monkeypatch.chdir(elsewhere)   # no data/crosstalk.rl here
    assert cli.main(["audit", "--eval", "esc50", "--train", "fsd50k_train"]) == 0
    assert capsys.readouterr().out.startswith("esc50: 2 of 5 clips (40.0%) share a source with a clip of fsd50k_train.")
    assert cli.main(["explain", "esc50:1-1001-A-0.wav"]) == 0
    assert "It shares a source recording with:" in capsys.readouterr().out


@pytest.mark.live
def test_agents_md_queries_run_through_bolt(served, store):
    """The fsid example in AGENTS.md returns what it says, matched as an integer."""
    _shipped_only(store)
    blocks = _cypher_blocks(REPO_ROOT / "AGENTS.md")
    assert blocks
    for stated, statement in blocks:
        _check_stated(stated, bolt_rows(served, statement, {}))


def test_agent_files_name_the_range_ends():
    """Design s10 item 4: a model's range has two named ends, never "low" and "high" in prose."""
    for path in (REPO_ROOT / "AGENTS.md", *DOCS):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\b(low|high)\b", text, flags=re.I), path.name
    for path in (REPO_ROOT / "AGENTS.md", REPO_ROOT / "docs" / "agents.md"):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "confirmed whole splits" in text and "all stated splits" in text, path.name


def test_agents_md_says_fsid_is_an_integer():
    text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "fsid is an integer" in text and "trust this block" in text
    assert any(re.search(r"\{fsid: \d+\}", statement) for _, statement in _cypher_blocks(REPO_ROOT / "AGENTS.md"))
