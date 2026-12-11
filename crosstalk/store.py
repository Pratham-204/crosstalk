"""The one place that knows where relate lives and how a store is opened.

Crosstalk runs the relate binary in <repo>/.relate/bin and never one found on PATH, with telemetry off.
Every open outside the build is read-only.
"""
import os
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_TELEMETRY_OFF = {"DO_NOT_TRACK": "1", "RELATE_TELEMETRY": "0"}


class RelateNotInstalled(RuntimeError):
    """The repo-local relate binary is missing. The message carries the install command."""


def install_command(windows: bool | None = None) -> str:
    """The command that puts relate in .relate/bin, for this system unless `windows` says otherwise."""
    if windows is None:
        windows = os.name == "nt"
    if windows:
        return ("powershell -ExecutionPolicy Bypass -File scripts\\install-relate.ps1"
                " (in Git Bash: bash scripts/install-relate.sh)")
    return "bash scripts/install-relate.sh"


def relate_bin(root: Path = REPO_ROOT) -> Path:
    """<root>/.relate/bin/relate (relate.exe on Windows). Never falls back to PATH."""
    path = root / ".relate" / "bin" / ("relate.exe" if os.name == "nt" else "relate")
    if not path.is_file():
        raise RelateNotInstalled(f"relate is not installed in {path.parent}. Run: {install_command()}")
    return path


def relate_env() -> dict[str, str]:
    """The environment for every relate process: the current one, with telemetry off."""
    return {**os.environ, **_TELEMETRY_OFF}


def relate_version() -> str:
    """The repo-local binary's version, for example "1.5.0"."""
    result = subprocess.run([str(relate_bin()), "--version"], env=relate_env(), capture_output=True, text=True,
                            check=True)
    match = re.search(r"Relate v(\S+)", result.stdout)
    if not match:
        raise RuntimeError(f"could not read a version from relate --version: {result.stdout.strip()[:80]!r}")
    return match.group(1)


def open_store(path: Path, read_only: bool = True):
    """A relate-db connection to the store at `path`. Read-only unless the build asks otherwise."""
    os.environ.update(_TELEMETRY_OFF)  # relate-db reads these in this process
    import relate

    return relate.connect(str(path), read_only=read_only)


def _statements(text: str) -> list[str]:
    """Split a query file on lines that end with ";". Comment-only chunks are dropped."""
    statements, current = [], []
    for line in text.splitlines():
        current.append(line)
        if line.rstrip().endswith(";"):
            chunk = "\n".join(current).rstrip().rstrip(";")
            current = []
            if any(part.strip() and not part.strip().startswith("//") for part in chunk.splitlines()):
                statements.append(chunk)
    return statements


def run_file(conn, query: Path, params: dict | None = None) -> list[list[dict]]:
    """Run each statement of a query file and return one list of row dicts per statement."""
    text = Path(query).read_text(encoding="utf-8")
    return [conn.execute(statement, params or {}).fetchall() for statement in _statements(text)]
