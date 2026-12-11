"""The `crosstalk` command.

    crosstalk fetch                      download the pinned metadata into data/raw/ and check each SHA-256
    crosstalk build --raw data/raw       run the adapters, build, check and ship data/crosstalk.rl
    crosstalk check --only published     print one PASS or FAIL line per number
    crosstalk serve                      HTTP Query API, Bolt and MCP on the store, read-only, loopback only
    crosstalk query "MATCH (n) RETURN count(n)"   one Cypher statement on the store, read-only

fetch, build and check hand their arguments to their own modules, so `crosstalk build --help` is the build's help.
serve and query run the repo-local relate (.relate/bin) with telemetry off and always open the store read-only:
a plain open asks for the writer lease, which a running serve holds, and fails with "storage locked".

serve takes its credential from RELATE_AUTH (USER:PASSWORD, or none), never from the command line, so it stays out
of the process list and the logs. Without it relate makes a token, prints it once and keeps it in <store>.auth-token,
which git ignores.

Every command that reads a store defaults to data/crosstalk.rl, the checked store the repository ships, looked up
from the working directory and then from the repository root, so an MCP host started elsewhere still finds it.
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from crosstalk.log import log_event, new_run_id
from crosstalk.store import REPO_ROOT, RelateNotInstalled, relate_bin, relate_env

DEFAULT_STORE = Path("data/crosstalk.rl")   # the shipped store; crosstalk build writes it when every check passes
DEFAULT_PORTS = {"http": 7474, "bolt": 7687, "mcp": 8000}   # Neo4j's usual HTTP and Bolt ports; relate's MCP example
OFF = "off"
OUTPUT_FORMATS = ("table", "json", "jsonl", "csv", "markdown", "toon")
STOP_SECONDS = 10


def _forward(module: str) -> Callable[[list[str]], int]:
    def run(argv: list[str]) -> int:
        import importlib

        return importlib.import_module(module).main(argv)
    return run


def _port_or(*keywords: str) -> Callable[[str], str]:
    def parse(text: str) -> str:
        if text in keywords or (text.isdigit() and 0 < int(text) < 65536):
            return text
        raise argparse.ArgumentTypeError(f"expected a port number or {' or '.join(keywords)}, not {text!r}")
    return parse


def _store_or_exit(store: Path, command: str) -> Path | None:
    """The store to open, or None after saying how to make it. The default is also looked up in the repo root."""
    if not store.exists() and store == DEFAULT_STORE and (REPO_ROOT / DEFAULT_STORE).exists():
        return REPO_ROOT / DEFAULT_STORE
    if not store.exists():
        how = "crosstalk build --raw data/raw" if store == DEFAULT_STORE else f"crosstalk build --raw data/raw --out {store}"
        print(f"crosstalk {command}: {store} does not exist. Build it first: {how}", file=sys.stderr)
        return None
    return store


def connection_lines(store: Path, surfaces: dict[str, str], user: str | None) -> list[str]:
    """What serve prints on stderr before relate starts: where each surface listens and who logs in. No secret."""
    lines = [f"crosstalk serve: {store.name}, read-only, on 127.0.0.1"]
    if surfaces["bolt"] != OFF:
        lines.append(f"  Neo4j Browser: open https://browser.neo4j.io and connect to bolt://127.0.0.1:{surfaces['bolt']} "
                     "(docs/browser.md)")
    if surfaces["http"] != OFF:
        lines.append(f"  HTTP Query API: POST http://127.0.0.1:{surfaces['http']}/db/neo4j/query/v2")
    if surfaces["mcp"] == "stdio":
        lines.append("  MCP: stdio, for the host that started this process (docs/agents.md)")
    elif surfaces["mcp"] != OFF:
        lines.append(f"  MCP: http://127.0.0.1:{surfaces['mcp']}/mcp, streamable HTTP (docs/agents.md)")
    if surfaces["mcp"] != "stdio" or surfaces["http"] != OFF or surfaces["bolt"] != OFF:
        lines.append(f"  User: {user}, with the password in RELATE_AUTH" if user else
                     f"  User: relate, with the token relate prints below and keeps in {store.name}.auth-token")
    return lines


def serve_command(store: Path, http: str, bolt: str, mcp: str) -> list[str]:
    """The relate serve command line. Loopback only (relate's default host) and always read-only."""
    command = [str(relate_bin()), "serve", "--database", str(store), "--read-only"]
    for flag, value in (("--http", http), ("--bolt", bolt), ("--mcp", mcp)):
        if value != OFF:
            command += [flag, value]
    return command


def _serve_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crosstalk serve",
        description="Serve the store read-only on 127.0.0.1: the HTTP Query API (Neo4j Browser and Query API v2 "
                    "clients), Bolt (Neo4j drivers, cypher-shell) and MCP (agents). Set RELATE_AUTH=USER:PASSWORD "
                    "for a fixed credential; otherwise relate prints a token once and keeps it in "
                    "<store>.auth-token. Stop with Ctrl+C.")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    parser.add_argument("--http", type=_port_or(OFF), help=f"HTTP port, or off (default {DEFAULT_PORTS['http']})")
    parser.add_argument("--bolt", type=_port_or(OFF), help=f"Bolt port, or off (default {DEFAULT_PORTS['bolt']})")
    parser.add_argument("--mcp", type=_port_or(OFF, "stdio"),
                        help=f"MCP port, stdio for an MCP host, or off (default {DEFAULT_PORTS['mcp']}). "
                             "With stdio, HTTP and Bolt are off unless you set them.")
    return parser


def _surfaces(args: argparse.Namespace) -> dict[str, str]:
    stdio = args.mcp == "stdio"
    chosen = {name: getattr(args, name) or (OFF if stdio else str(DEFAULT_PORTS[name])) for name in ("http", "bolt")}
    chosen["mcp"] = args.mcp or str(DEFAULT_PORTS["mcp"])
    return chosen


def serve(argv: list[str]) -> int:
    parser = _serve_parser()
    args = parser.parse_args(argv)
    surfaces = _surfaces(args)
    if all(value == OFF for value in surfaces.values()):
        parser.error("every surface is off; leave at least one of --http, --bolt and --mcp on")
    store = _store_or_exit(args.store, "serve")
    if store is None:
        return 1
    args.store = store
    command = serve_command(args.store, surfaces["http"], surfaces["bolt"], surfaces["mcp"])
    auth = os.environ.get("RELATE_AUTH", "")
    user = auth.split(":", 1)[0] if ":" in auth else None
    for line in connection_lines(args.store, surfaces, user):
        print(line, file=sys.stderr, flush=True)
    run_id = new_run_id()
    log_event(run_id, "serve", "start", store=str(args.store), **surfaces)
    started = time.monotonic()
    # stdin and stdout stay the terminal's (or the MCP host's): with --mcp stdio they carry the JSON-RPC stream.
    process = subprocess.Popen(command, env=relate_env())

    def stop(*_: object) -> None:
        if process.poll() is None:
            process.terminate()

    previous = {sig: signal.signal(sig, stop) for sig in _stop_signals()}
    try:
        code = process.wait()
    except KeyboardInterrupt:   # Ctrl+C reaches relate too; give it time to close the store
        try:
            code = process.wait(timeout=STOP_SECONDS)
        except subprocess.TimeoutExpired:
            process.terminate()
            code = process.wait()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    log_event(run_id, "serve", "stop", store=str(args.store), exit_code=code,
              seconds=round(time.monotonic() - started, 1))
    return code


def _stop_signals() -> list[int]:
    names = ("SIGTERM", "SIGBREAK", "SIGHUP")   # SIGBREAK is Windows' Ctrl+Break; SIGHUP is POSIX only
    return [getattr(signal, name) for name in names if hasattr(signal, name)]


def query(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk query",
                                     description="Run one Cypher statement on the store, read-only, with the repo's "
                                                 "relate. Works beside a running crosstalk serve.")
    parser.add_argument("statement", help="the Cypher statement")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    parser.add_argument("--param", action="append", default=[], metavar="NAME=VALUE",
                        help="bind $NAME; VALUE is read as a JSON scalar, a bare word is a string (repeatable)")
    parser.add_argument("--format", choices=OUTPUT_FORMATS,
                        help="output format (default: table on a terminal, jsonl when piped)")
    args = parser.parse_args(argv)
    for param in args.param:
        if "=" not in param or not param.split("=", 1)[0]:
            parser.error(f"--param {param!r}: expected NAME=VALUE")
    store = _store_or_exit(args.store, "query")
    if store is None:
        return 1
    command = [str(relate_bin()), "query", "--database", str(store), "--read-only"]
    for param in args.param:
        command += ["--param", param]
    if args.format:
        command += ["--format", args.format]
    return subprocess.run(command + [args.statement], env=relate_env()).returncode


COMMANDS: dict[str, tuple[Callable[[list[str]], int], str]] = {
    "fetch": (_forward("crosstalk.fetch"), "download the pinned metadata into data/raw/ and check each SHA-256"),
    "build": (_forward("crosstalk.build"), "run the adapters and build the store"),
    "check": (_forward("crosstalk.check"), "compare Relate's counts with the recount and published numbers"),
    "serve": (serve, "serve the store read-only: HTTP Query API, Bolt and MCP on 127.0.0.1"),
    "query": (query, "run one Cypher statement on the store, read-only"),
}


def _usage() -> str:
    width = max(len(name) for name in COMMANDS)
    lines = ["usage: crosstalk <command> [options]", "", "commands:"]
    lines += [f"  {name:<{width}}  {summary}" for name, (_, summary) in COMMANDS.items()]
    lines += ["", "crosstalk <command> --help shows a command's options. crosstalk --version prints the version."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(_usage())
        return 0 if argv else 2
    if argv[0] == "--version":
        from importlib.metadata import version

        print(f"crosstalk {version('crosstalk')}")
        return 0
    entry = COMMANDS.get(argv[0])
    if entry is None:
        print(f"crosstalk: unknown command {argv[0]!r}\n\n{_usage()}", file=sys.stderr)
        return 2
    try:
        return entry[0](argv[1:])
    except RelateNotInstalled as error:
        print(f"crosstalk {argv[0]}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
