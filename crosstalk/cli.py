"""The `crosstalk` command.

    crosstalk fetch                      download the pinned metadata into data/raw/ and check each SHA-256
    crosstalk build --raw data/raw       run the adapters, build, check and ship data/crosstalk.rl
    crosstalk check --only published     print one PASS or FAIL line per number
    crosstalk serve                      HTTP Query API, Bolt and MCP on the store, read-only, loopback only
    crosstalk query "MATCH (n) RETURN count(n)"   one Cypher statement on the store, read-only
    crosstalk model Pengi                what one model's stated training data shares with the benchmarks it reports
    crosstalk clean-manifest --eval esc50 --train fsd50k_train wavcaps_fs > clean.csv
                                         the clips of a split that share no source with the training splits
    crosstalk audit-manifest clean.csv --train fsd50k_train wavcaps_fs
                                         count the clips of that file that share a source with the training splits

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
import csv
import io
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from crosstalk import manifest
from crosstalk.log import log_event, new_run_id
from crosstalk.schema import SPLITS, uid
from crosstalk.store import REPO_ROOT, RelateNotInstalled, open_store, relate_bin, relate_env, relate_version, run_file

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


# audit and explain read the store through relate-db, read-only, with the query files lane A owns.

QUERIES = REPO_ROOT / "queries"
AUDIT_QUERY = "queries/07-audit-manifest.cypher"
EXPLAIN_QUERY = "queries/03-proof-path.cypher"
EXPOSURE_NOTE = ("This is exposure, not effect: it shows which clips a model trained on these splits may have heard, "
                 "not how much any score moved.")
VIDEO_NOTE = ("For YouTube splits a shared source is the same video, which need not mean the same seconds of "
              "audio; the manifest's source_id is the video ID.")
SOURCE_WORDS = {"recording": "Freesound recording", "video": "YouTube video"}
SHARES = {"recording": "shares a source recording with", "video": "comes from the same YouTube video as"}


def _split_list(text: str) -> list[str]:
    return [name.strip() for name in text.split(",") if name.strip()]


def _check_splits(parser: argparse.ArgumentParser, names: list[str], flag: str) -> None:
    unknown = [name for name in names if name not in SPLITS]
    if unknown:
        parser.error(f"{flag}: unknown split {', '.join(unknown)}. Splits: {', '.join(SPLITS)}")


def _refuse(parser: argparse.ArgumentParser, run_id: str, command: str, reason: str, message: str) -> None:
    """Log why the command stopped, then exit 2 with one line on stderr, as argparse does for a bad argument."""
    log_event(run_id, command, "refused", reason=reason)
    parser.error(message)


def _require_train(parser: argparse.ArgumentParser, train: list[str], run_id: str, command: str) -> None:
    """--train "," names no split; refuse it before any store opens, or the count is against nothing."""
    if not train:
        _refuse(parser, run_id, command, "no_train_split", f"--train: no split named. Splits: {', '.join(SPLITS)}")


class ClipsError(ValueError):
    """The --clips file could not be read."""


def _read_clip_ids(path: Path, eval_split: str) -> list[str]:
    """One uid per line ("esc50:1-100032-A-0.wav"), or a bare clip_id that gets the eval split's prefix."""
    try:
        content = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ClipsError(f"--clips: {path} does not exist") from None
    except OSError as error:
        raise ClipsError(f"--clips: {path} cannot be read: {error.strerror or error}") from None
    except UnicodeDecodeError:
        raise ClipsError(f"--clips: {path} is not UTF-8 text with one uid or clip_id per line") from None
    ids = []
    for line in content.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            ids.append(text if text.startswith(f"{eval_split}:") else uid(eval_split, text))
    return list(dict.fromkeys(ids))


def run_audit(store: Path, eval_split: str, train: list[str], clip_ids: list[str] | None) -> dict:
    """The audit as data: the affected count, the denominator, the count per training split and the manifest."""
    conn = open_store(store)
    try:
        (manifest,) = run_file(conn, QUERIES / "07-audit-manifest.cypher",
                               {"train": train, "eval": eval_split, "clip_ids": clip_ids})
        (sizes,) = run_file(conn, QUERIES / "checks" / "split-sizes.cypher")
        found = None
        if clip_ids is not None:
            found = conn.execute("MATCH (c:Clip)-[:IN_SPLIT]->(:Split {name: $eval}) WHERE c.uid IN $ids "
                                 "RETURN c.uid AS uid", {"eval": eval_split, "ids": clip_ids}).fetchall()
    finally:
        conn.close()
    manifest = sorted((dict(row) for row in manifest),  # relate-db rows are not plain dicts
                      key=lambda row: (row["eval_uid"], row["train_split"], row["source_id"]))
    by_split = {name: len({row["eval_uid"] for row in manifest if row["train_split"] == name}) for name in train}
    result = {
        "eval": eval_split, "train": train, "affected": len({row["eval_uid"] for row in manifest}),
        "of": {row["split"]: row["size"] for row in sizes}[eval_split] if clip_ids is None else len(clip_ids),
        "by_train_split": by_split, "manifest": manifest,
    }
    if found is not None:
        result["not_in_store"] = sorted(set(clip_ids) - {row["uid"] for row in found})
    return result


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def audit(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="crosstalk audit",
        description="Count the clips of one evaluation split that share a source (a Freesound recording or a YouTube "
                    "video) with a clip of any of the training splits, and list each one.")
    parser.add_argument("--eval", required=True, help="the split to audit, for example esc50")
    parser.add_argument("--train", required=True, action="append",
                        help="training splits, comma-separated or repeated, for example fsd50k_train,wavcaps_fs")
    parser.add_argument("--clips", type=Path, help="audit only these clips: a file with one uid or clip_id per line")
    parser.add_argument("--out", type=Path, help="write the manifest (one row per clip, source and split) as CSV")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    args = parser.parse_args(argv)
    run_id = new_run_id()
    train = list(dict.fromkeys(name for text in args.train for name in _split_list(text)))
    _check_splits(parser, [args.eval], "--eval")
    _require_train(parser, train, run_id, "audit")
    _check_splits(parser, train, "--train")
    if args.eval in train:
        parser.error(f"--train names {args.eval}, the split being audited; a split is never audited against itself")
    try:
        clip_ids = _read_clip_ids(args.clips, args.eval) if args.clips else None
    except ClipsError as error:   # the log keeps the reason, not the path the user typed
        _refuse(parser, run_id, "audit", "clips_unreadable", str(error))
    if clip_ids == []:
        parser.error(f"--clips: {args.clips} lists no clips")
    store = _store_or_exit(args.store, "audit")
    if store is None:
        return 1
    args.store = store
    log_event(run_id, "audit", "start", store=str(args.store), eval=args.eval, train=train,
              listed=None if clip_ids is None else len(clip_ids))   # a failed open or query still leaves a line
    result = run_audit(args.store, args.eval, train, clip_ids)
    result["query_file"], result["relate_version"] = AUDIT_QUERY, relate_version()
    log_event(run_id, "audit", "done", store=str(args.store), eval=args.eval, train=train,
              affected=result["affected"], of=result["of"], listed=None if clip_ids is None else len(clip_ids))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["eval_uid", "source_kind", "source_id", "train_split"],
                                    lineterminator="\n")
            writer.writeheader()
            writer.writerows(result["manifest"])
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    what = "listed clips" if clip_ids is not None else "clips"
    print(f"{args.eval}: {result['affected']:,} of {result['of']:,} {what} ({_percent(result['affected'], result['of'])}) "
          f"share a source with a clip of {' or '.join(train)}.")
    width = max(len(name) for name in train)
    for name, count in result["by_train_split"].items():
        print(f"  {name:<{width}}  {count:,} {'clip' if count == 1 else 'clips'}")
    if result.get("not_in_store"):
        print(f"{len(result['not_in_store']):,} listed clips are not in {args.eval} in this store, "
              f"for example {result['not_in_store'][0]}.")
    if SPLITS[args.eval].family == "youtube":
        print(VIDEO_NOTE)
    print(f"Counted by {AUDIT_QUERY} on Relate {result['relate_version']}.")
    print(EXPOSURE_NOTE)
    if args.out:
        print(f"Manifest: {len(result['manifest']):,} rows in {args.out}.")
    elif result["affected"]:
        print("Each clip and the source it shares: add --out manifest.csv. One clip's path: crosstalk explain <uid>.")
    return 0


def run_explain(store: Path, clip_uid: str) -> list[dict]:
    conn = open_store(store)
    try:
        (rows,) = run_file(conn, QUERIES / "03-proof-path.cypher", {"uid": clip_uid})
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _explain_text(rows: list[dict]) -> list[str]:
    first = rows[0]
    kind = first["source_kind"]
    role = SPLITS[first["eval_split"]].role if first["eval_split"] in SPLITS else "split"
    if kind is None:
        return [f"{first['eval_uid']} ({first['eval_split']}, {role}) has no source in the store, so it shares "
                "nothing with another split. Clotho lists a few clips as \"Not found\"."]
    lines = [f"{first['eval_uid']} ({first['eval_split']}, {role}) is cut from "
             f"{SOURCE_WORDS[kind]} {first['source_id']}."]
    paths = [row for row in rows if row["train_uid"] is not None]
    if not paths:
        return lines + ["No clip of another split shares that source."]
    lines.append(f"It {SHARES[kind]}:")
    clips: dict[tuple[str, str], list[str]] = {}
    models: dict[str, list[str]] = {}
    for row in paths:
        clips.setdefault((row["train_split"], row["train_role"]), [])
        if row["train_uid"] not in clips[(row["train_split"], row["train_role"])]:
            clips[(row["train_split"], row["train_role"])].append(row["train_uid"])
        if row["model"]:
            entry = f"{row['model']} ({row['model_status']})"
            if entry not in models.setdefault(row["train_split"], []):
                models[row["train_split"]].append(entry)
    for (split, role), uids in clips.items():
        lines.append(f"  {split} ({role}): {', '.join(uids)}")
        if models.get(split):
            lines.append(f"    papers that say they trained on {split}: {', '.join(models[split])}")
    return lines + [EXPOSURE_NOTE]


def explain(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="crosstalk explain",
        description="Show the path behind one clip: its source, every clip of another split cut from that source, "
                    "and the models whose papers say they trained on that split.")
    parser.add_argument("uid", help="a clip uid, split:clip_id, for example esc50:1-100032-A-0.wav")
    parser.add_argument("--json", action="store_true", help="print query 03's rows as JSON")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    args = parser.parse_args(argv)
    split = args.uid.split(":", 1)[0]
    if ":" not in args.uid or split not in SPLITS:
        parser.error(f"{args.uid!r} is not a uid: expected split:clip_id with a split from {', '.join(SPLITS)}")
    store = _store_or_exit(args.store, "explain")
    if store is None:
        return 1
    args.store = store
    run_id = new_run_id()
    log_event(run_id, "explain", "start", store=str(args.store), uid=args.uid)
    rows = run_explain(args.store, args.uid)
    paths = sum(1 for row in rows if row["train_uid"] is not None)
    outcome = "unknown_uid" if not rows else "found" if paths else "unaffected"
    log_event(run_id, "explain", outcome, store=str(args.store), uid=args.uid, paths=paths)
    if not rows:
        reason = f"{args.uid} is not in this store."
        info = SPLITS[split]
        if info.family == "youtube" and info.role == "training":
            reason += (" The store keeps a YouTube training clip only when its video sits in two or more splits; "
                       "if the uid is right, this clip's video is in no other split.")
        print(reason, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print("\n".join(_explain_text(rows) + [f"Traced by {EXPLAIN_QUERY} on Relate {relate_version()}."]))
    return 0


# clean-manifest and audit-manifest: design goal 5. crosstalk/manifest.py reads the store and the file.

VIDEO_LEVEL = "For YouTube splits a shared source is the same video, which need not mean the same seconds of audio."


def _train_splits(parser: argparse.ArgumentParser, groups: list[list[str]], run_id: str, command: str) -> list[str]:
    """--train as one list: names separated by spaces or commas, or the flag repeated. Each name once."""
    train = list(dict.fromkeys(name for group in groups for text in group for name in _split_list(text)))
    _require_train(parser, train, run_id, command)
    _check_splits(parser, train, "--train")
    return train


def _add_train(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--train", required=True, action="append", nargs="+", metavar="SPLIT",
                        help="the training splits, for example fsd50k_train wavcaps_fs")


def _manifest_to_stdout(rows: list[dict]) -> None:
    """The CSV as UTF-8 bytes with one LF per row, whatever the console's code page, so a redirect holds only CSV."""
    text = io.StringIO(newline="")
    manifest.write_csv(rows, text)
    sys.stdout.flush()
    binary = getattr(sys.stdout, "buffer", None)
    if binary is None:   # a stand-in stdout that only takes text
        sys.stdout.write(text.getvalue())
    else:
        binary.write(text.getvalue().encode("utf-8"))
        binary.flush()


def clean_manifest(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="crosstalk clean-manifest",
        description="Write a clean manifest: the clips of one split that share no source (a Freesound recording or a "
                    "YouTube video) with any clip of the training splits. CSV with the columns "
                    f"{','.join(manifest.COLUMNS)}, ordered by uid, on stdout or in --out. The summary and the logs "
                    "go to stderr, so a redirect holds only CSV. crosstalk audit-manifest checks the file.")
    parser.add_argument("--eval", required=True, help="the split to clean, for example esc50")
    _add_train(parser)
    parser.add_argument("--out", type=Path, help="write the CSV to this file as UTF-8 instead of stdout")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    args = parser.parse_args(argv)
    run_id = new_run_id()
    _check_splits(parser, [args.eval], "--eval")
    train = _train_splits(parser, args.train, run_id, "clean-manifest")
    if args.eval in train:
        parser.error(f"--train names {args.eval}, the split being cleaned; a split is never audited against itself")
    store = _store_or_exit(args.store, "clean-manifest")
    if store is None:
        return 1
    started = time.monotonic()
    log_event(run_id, "clean-manifest", "start", store=str(store), eval=args.eval, train=train)
    result = manifest.clean(store, args.eval, train)
    kept = result["kept"]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="") as handle:
            manifest.write_csv(kept, handle)
    else:
        _manifest_to_stdout(kept)
    log_event(run_id, "clean-manifest", "done", store=str(store), eval=args.eval, train=train, clips=result["size"],
              held=result["held"], dropped=result["dropped"], kept=len(kept), to_file=bool(args.out),
              seconds=round(time.monotonic() - started, 1))
    lines = [f"{args.eval}: {result['size']:,} clips, {result['dropped']:,} dropped, {len(kept):,} kept",
             f"A dropped clip shares a source with a clip of {' or '.join(train)}."]
    absent = result["size"] - result["held"]
    if absent:
        lines.append(f"{absent:,} more {'clip' if absent == 1 else 'clips'} of {args.eval} "
                     f"{'is' if absent == 1 else 'are'} not in the store, so not in the manifest. The store keeps a "
                     "YouTube training clip only when its video sits in two or more splits.")
    if SPLITS[args.eval].family == "youtube":
        lines.append(VIDEO_LEVEL)
    lines += [f"Counted by {AUDIT_QUERY} on Relate {relate_version()}.", EXPOSURE_NOTE]
    if args.out:
        lines.append(f"Manifest: {len(kept):,} rows in {args.out}. "
                     f"Audit it: crosstalk audit-manifest {args.out} --train {' '.join(train)}")
    print("\n".join(lines), file=sys.stderr)
    return 0


def _aligned(rows: list[dict], columns: tuple[str, ...]) -> list[str]:
    widths = [max(len(column), *(len(str(row[column])) for row in rows)) for column in columns]
    table = [columns, *([str(row[column]) for column in columns] for row in rows)]
    return ["  " + "  ".join(f"{cell:<{width}}" for cell, width in zip(line, widths)).rstrip() for line in table]


def audit_manifest(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="crosstalk audit-manifest",
        description="Audit a manifest file: for each split in it, count the listed clips that share a source with a "
                    "clip of the training splits, and list each one as query 07 returns it. MANIFEST is CSV with a "
                    "header that names a uid column, as crosstalk clean-manifest writes it. Only the uid column is "
                    "read: a clip's split is the part of its uid before the colon. UTF-8 and UTF-16 both read, so "
                    "a file made with > in Windows PowerShell works. The exit code is 0 whatever the count.")
    parser.add_argument("manifest", type=Path, metavar="MANIFEST", help="the manifest file, for example clean.csv")
    _add_train(parser)
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    args = parser.parse_args(argv)
    run_id = new_run_id()
    train = _train_splits(parser, args.train, run_id, "audit-manifest")
    try:
        uids = manifest.read_uids(args.manifest)
    except manifest.ManifestError as error:
        parser.error(str(error))
    store = _store_or_exit(args.store, "audit-manifest")
    if store is None:
        return 1
    started = time.monotonic()
    log_event(run_id, "audit-manifest", "start", store=str(store), train=train, listed=len(uids))
    try:
        results = manifest.audit(store, uids, train)
    except manifest.ManifestError as error:
        log_event(run_id, "audit-manifest", "refused", store=str(store), reason=error.reason, **error.counts)
        parser.error(str(error))
    log_event(run_id, "audit-manifest", "done", store=str(store), train=train, listed=len(uids),
              affected={result["split"]: result["affected"] for result in results},
              seconds=round(time.monotonic() - started, 1))
    for result in results:
        print(f"{result['split']}: {result['affected']:,} of {result['listed']:,} listed clips "
              f"({_percent(result['affected'], result['listed'])}) share a source with a clip of {' or '.join(train)}.")
        if result["rows"]:
            print("\n".join(_aligned(result["rows"], manifest.AUDIT_COLUMNS)))
    if any(SPLITS[result["split"]].family == "youtube" for result in results):
        print(VIDEO_LEVEL)
    print(f"Counted by {AUDIT_QUERY} on Relate {relate_version()}.")
    print(EXPOSURE_NOTE)
    return 0


# model reads query 06 through export_page, so the page and the terminal say the same thing.

def _span(low: int, high: int, size: int) -> str:
    """A model's range by its two named ends (design s10 item 4), never as low and high."""
    from crosstalk.export_page import CONFIRMED_END, STATED_END

    if low == high:
        return f"{low:,} of {size:,} clips ({_percent(low, size)}) through {CONFIRMED_END} and {STATED_END} alike"
    return (f"{low:,} of {size:,} clips ({_percent(low, size)}) through {CONFIRMED_END}, "
            f"{high:,} ({_percent(high, size)}) through {STATED_END}")


def _model_label(entry: dict) -> str:
    return f"{entry['name']} (partial)" if entry.get("partial") else entry["name"]


def _model_text(entry: dict) -> list[str]:
    from crosstalk.export_page import PARTIAL_NOTE, STATED_END, SUCCESSOR_LABEL, SUCCESSOR_NOTE

    edges = {(e["edge_id"], e["train_split"]): e for e in entry["edges"]}
    lines = [_model_label(entry)]
    if entry.get("partial"):
        lines.append(f"  {PARTIAL_NOTE}")
    lines.append(f"  On overlap, the paper: \"{entry['overlap_statement']}\" ({entry['overlap_url']})")
    quoted: set[int] = set()   # each models.csv line's quote prints once, under its first count
    for bench in entry["benchmarks"]:
        lines += ["", f"{bench['benchmark']}: {_span(bench['low'], bench['high'], bench['benchmark_size'])}."]
        if bench["cleaned"]:
            lines.append("  The paper says it removed overlaps with this benchmark.")
        for metric in bench["metrics"]:
            caveat = f", the paper's own label: \"{metric['caveat']}\"" if metric["caveat"] else ""
            setting = f" on {metric['setting']}" if metric.get("setting") else ""   # tells apart numbers on one benchmark
            lines.append(f"  reported {metric['metric']} {metric['value']}{setting}{caveat}")
        width = max(len(row["train_split"]) for row in bench["per_edge"]) if bench["per_edge"] else 0
        notes: dict[str, list[str]] = {}   # note -> the splits it applies to, in row order
        for row in bench["per_edge"]:
            edge = edges[(row["edge_id"], row["train_split"])]
            end = "" if edge["counts_in_low"] else f", {STATED_END} only"
            label = f", {SUCCESSOR_LABEL}" if edge["successor"] else ""
            lines.append(f"  line {edge['edge_id']:>3}  {row['train_split']:<{width}}  {row['affected']:>7,}  "
                         f"{edge['status']}, {edge['coverage']}, {edge['exposure_type']}{end}{label}")
            if edge["edge_id"] not in quoted:
                quoted.add(edge["edge_id"])
                lines.append(f"            \"{edge['quote']}\" ({edge['url']})")
            if not row["affected"]:
                continue   # a note qualifies a count; a zero needs none
            for note in ((edge["note"],) if edge["note"] else ()) + ((SUCCESSOR_NOTE,) if edge["successor"] else ()):
                splits = notes.setdefault(note, [])
                if row["train_split"] not in splits:
                    splits.append(row["train_split"])
        lines += [f"  {', '.join(splits)}: {note}" for note, splits in notes.items()]
    if entry["not_in_graph"]:
        lines.append("")
        lines += [f"Not counted: {row['table_split']}. {row['note']}" for row in entry["not_in_graph"]]
    return lines


def model(argv: list[str]) -> int:
    from crosstalk.export_page import RANGE_NOTE, ExportError, default_unions, model_names, read_model_view

    parser = argparse.ArgumentParser(
        prog="crosstalk model",
        description="What a model's stated training data shares with the benchmarks it reports (query 06): per "
                    "benchmark, the count of clips that share a source with that data through confirmed whole splits and "
                    "through all stated splits, and the count through each training split its paper names. Without a "
                    "name, one line per model and benchmark.")
    parser.add_argument("name", nargs="?", help="a model name as the model table writes it, for example Pengi")
    parser.add_argument("--json", action="store_true", help="print the model view as JSON, quotes included")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE, help=f"the store (default {DEFAULT_STORE})")
    parser.add_argument("--unions", type=Path,
                        help="the model recount's answer file, for the training data the graph does not hold "
                             "(default: oracle/model_unions.json, or the fixture's for a store under fixtures/)")
    args = parser.parse_args(argv)
    store = _store_or_exit(args.store, "model")
    if store is None:
        return 1
    args.store = store   # the path the lookup found, as audit and explain open it
    run_id = new_run_id()
    name = None
    if args.name:
        names = model_names(args.store)
        match = [known for known in names if known.lower() == args.name.lower()]
        if not match:
            log_event(run_id, "model", "unknown", store=str(args.store), models=len(names))
            print(f"crosstalk model: no model {args.name!r} reports a benchmark in this store. Models: "
                  f"{', '.join(names)}", file=sys.stderr)
            return 1
        name = match[0]
    try:
        view = read_model_view(args.store, name, args.unions or default_unions(args.store))
    except ExportError as error:
        print(f"crosstalk model: {error}", file=sys.stderr)
        return 1
    log_event(run_id, "model", "shown", store=str(args.store), model=name, models=len(view["models"]))
    if args.json:
        print(json.dumps(view if name is None else {"model": view["models"][0], "strip": view["strip"]}, indent=2,
                         ensure_ascii=False))
        return 0
    if name is None:
        width = max((len(_model_label(entry)) for entry in view["models"]), default=0)
        for entry in view["models"]:
            for bench in entry["benchmarks"]:
                print(f"{_model_label(entry):<{width}}  {bench['benchmark']:<15}  "
                      f"{_span(bench['low'], bench['high'], bench['benchmark_size'])}")
        if view["strip"]:
            print("\nPapers that say they removed overlaps:")
            for row in view["strip"]:
                what = "applied the list" if row["edge"] == "APPLIED" else "removed overlaps with"
                print(f"  {row['model']} {what} {row['target']}")
        if any(entry["partial"] for entry in view["models"]):
            from crosstalk.export_page import PARTIAL_NOTE
            print(f"\n{PARTIAL_NOTE}")
        print("\nOne model's training splits and quotes: crosstalk model <name>.")
    else:
        print("\n".join(_model_text(view["models"][0])))
    print(RANGE_NOTE)
    print(EXPOSURE_NOTE)
    return 0


COMMANDS: dict[str, tuple[Callable[[list[str]], int], str]] = {
    "fetch": (_forward("crosstalk.fetch"), "download the pinned metadata into data/raw/ and check each SHA-256"),
    "build": (_forward("crosstalk.build"), "run the adapters and build the store"),
    "check": (_forward("crosstalk.check"), "compare Relate's counts with the recount and published numbers"),
    "serve": (serve, "serve the store read-only: HTTP Query API, Bolt and MCP on 127.0.0.1"),
    "query": (query, "run one Cypher statement on the store, read-only"),
    "audit": (audit, "count and list the clips of a split that share a source with training splits"),
    "explain": (explain, "show the path behind one clip: its source, the other splits and the models"),
    "model": (model, "what a model's stated training data shares with the benchmarks it reports"),
    "clean-manifest": (clean_manifest, "write the clips of a split that share no source with training splits, as CSV"),
    "audit-manifest": (audit_manifest, "count the clips of a manifest file that share a source with training splits"),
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
