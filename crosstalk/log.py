"""One JSON line per step, to stderr and to build/logs/<run_id>.jsonl.

This module holds no counting or parsing logic, so the adapters, the build and both recounts may import it.
Callers pass IDs, counts, paths and hashes. Never pass a name, a token or a password.
"""
import json
import secrets
import sys
from datetime import datetime
from pathlib import Path

LOG_DIR = Path("build") / "logs"


def new_run_id() -> str:
    """A sortable id for one run: local time to the second, then 6 hex characters."""
    return datetime.now().strftime("%Y%m%dT%H%M%S-") + secrets.token_hex(3)


def log_event(run_id: str, stage: str, event: str, **fields: object) -> None:
    """Append one JSON line for `event` to stderr and to the run's file under LOG_DIR (relative to the cwd)."""
    record = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_id": run_id,
        "stage": stage,
        "event": event,
        **fields,
    }
    line = json.dumps(record, ensure_ascii=False, default=str)
    print(line, file=sys.stderr)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / f"{run_id}.jsonl", "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
