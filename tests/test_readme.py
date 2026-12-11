"""The README is the only instruction a judge follows, so these tests keep it runnable and in the organizers' shape."""
import importlib.util
import json
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from crosstalk import check, cli
from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT

README = REPO_ROOT / "README.md"
DATA_LICENSES = REPO_ROOT / "DATA_LICENSES.md"
FIXTURE = REPO_ROOT / "fixtures" / "tiny.rl"
QUERY_PAGE = REPO_ROOT / "site" / "query.html"
QUERY_PAGE_URL = "https://pratham-204.github.io/crosstalk/query.html"
SUBGRAPH_MANIFEST = REPO_ROOT / "site" / "subgraph" / "manifest.json"
RELATE_WASM = REPO_ROOT / "site" / "vendor" / "relate-wasm"
# The organizers' README template, in its order (relate.devpost.com, README TEMPLATE).
TEMPLATE_HEADINGS = ["Use case", "How it uses Relate", "Mode", "Why this mode", "What the graph models",
                     "Setup and run", "Where the data lives"]
SHELLS = {"", "bash", "sh", "shell", "console", "powershell"}
FORBIDDEN = ("same clip", "cheat", "inflat", "leak", "familiar")   # each one claims an effect, or more than a shared source


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _blocks(text: str) -> list[tuple[str, str]]:
    """Every fenced block as (language, body)."""
    return re.findall(r"^```(\w*)\n(.*?)^```", text, flags=re.M | re.S)


def _prose(text: str) -> str:
    return re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)


def _section(text: str, heading: str) -> str:
    """The text under a level-2 heading, up to the next level-2 heading."""
    match = re.search(rf"^## {re.escape(heading)}[ \t]*\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S)
    assert match, f"README.md has no '## {heading}' section"
    return match.group(1)


def _commands(section: str) -> list[str]:
    lines = []
    for language, body in _blocks(section):
        if language.lower() in SHELLS:
            lines += [line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith("#")]
    return lines


def _help(command: str, cache: dict[str, str] = {}) -> str:
    if command not in cache:
        cache[command] = subprocess.run([sys.executable, "-m", "crosstalk.cli", command, "--help"], cwd=REPO_ROOT,
                                        capture_output=True, text=True, timeout=120).stdout
    return cache[command]


def _missing(line: str) -> str | None:
    """Why a README command line cannot run in this repo, or None when every part of it exists."""
    words = line.split()
    first = words[0]
    if first == "crosstalk":
        if len(words) < 2 or words[1] not in cli.COMMANDS:
            return "no such crosstalk command"
        flags = re.findall(r"(?<!\S)--[a-z][a-z-]*", re.split(r"[\"']", line)[0])
        unknown = [flag for flag in flags if not re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", _help(words[1]))]
        return f"crosstalk {words[1]} has no {', '.join(unknown)}" if unknown else None
    if first in ("bash", "sh", "powershell", "pwsh"):
        scripts = [word.replace("\\", "/") for word in words[1:] if word.replace("\\", "/").startswith("scripts/")]
        absent = [script for script in scripts if not (REPO_ROOT / script).is_file()]
        return "names no script under scripts/" if not scripts else (f"no {absent[0]}" if absent else None)
    if first == "python" and words[1:2] == ["-m"]:
        return None if len(words) > 2 and importlib.util.find_spec(words[2]) else "no such module"
    if first == "pip":
        extras = re.findall(r"\.\[([\w,-]+)\]", line)
        known = tomllib.loads(_text(REPO_ROOT / "pyproject.toml"))["project"]["optional-dependencies"]
        absent = [name for group in extras for name in group.split(",") if name not in known]
        return f"pyproject.toml has no extra {absent[0]}" if absent else None
    if first.replace("\\", "/").startswith(".relate/bin/relate"):
        return None   # the install script puts the binary there
    if first in ("git", "cd", "source") or first.replace("\\", "/").startswith(".venv/"):
        return None
    return "not a command this repo provides"


def test_template_headings_in_order():
    headings = [match.group(1).strip() for match in re.finditer(r"^#{2,3} (.+)$", _prose(_text(README)), flags=re.M)]
    absent = [heading for heading in TEMPLATE_HEADINGS if heading not in headings]
    assert not absent, f"README.md lacks the template headings {absent}"
    positions = [headings.index(heading) for heading in TEMPLATE_HEADINGS]
    assert positions == sorted(positions), "the template headings are out of order"


def test_every_setup_command_exists():
    commands = _commands(_section(_text(README), "Setup and run"))
    problems = [f"{line}  ({reason})" for line in commands if (reason := _missing(line))]
    assert not problems, "README.md, Setup and run:\n" + "\n".join(problems)
    for needed in ("install-relate.sh", "install-relate.ps1", "crosstalk serve", "crosstalk audit",
                   "crosstalk fetch", "crosstalk build"):
        assert any(needed in line for line in commands), f"Setup and run has no {needed} line"


@pytest.mark.parametrize("line, reason", [
    ("crosstalk no-such-command --eval esc50", "no such crosstalk command"),
    ("crosstalk audit --eval esc50 --training fsd50k_train", "crosstalk audit has no --training"),
    ("bash scripts/install-everything.sh", "no scripts/install-everything.sh"),
    ("python -m crosstalk.no_such_module", "no such module"),
    ('pip install -e ".[docs]"', "pyproject.toml has no extra docs"),
    ("relate serve --database data/crosstalk.rl", "not a command this repo provides"),
])
def test_a_command_that_does_not_exist_is_caught(line, reason):
    assert _missing(line) == reason


def test_clean_manifest_commands_leave_nothing_affected(capsys, tmp_path, monkeypatch):
    """The README's two manifest commands as written, on the fixture store: the file the first writes audits to zero."""
    lines = [line for line in _commands(_section(_text(README), "Setup and run"))
             if line.split()[:2] in (["crosstalk", "clean-manifest"], ["crosstalk", "audit-manifest"])]
    assert [line.split()[1] for line in lines] == ["clean-manifest", "audit-manifest"], "one of each, cleaning first"
    clean, audit = (shlex.split(line)[1:] for line in lines)
    monkeypatch.chdir(tmp_path)   # the manifest and the logs land in the test's own folder
    assert cli.main([*clean, "--store", str(FIXTURE)]) == 0
    assert "esc50: 5 clips, 3 dropped, 2 kept" in capsys.readouterr().err.splitlines()   # the fixture's esc50
    assert cli.main([*audit, "--store", str(FIXTURE)]) == 0   # it reads the file the first command wrote
    assert capsys.readouterr().out.splitlines()[0] == ("esc50: 0 of 2 listed clips (0.0%) share a source with a clip of "
                                                       "fsd50k_train or wavcaps_fs.")


@pytest.mark.parametrize("path", [README, DATA_LICENSES], ids=lambda path: path.name)
def test_links_point_at_files_in_the_repo(path):
    targets = re.findall(r"\]\(([^)\s]+)\)", _prose(_text(path)))
    local = [target.split("#")[0] for target in targets if not re.match(r"[a-z]+:|#", target)]
    absent = [target for target in local if target and not (REPO_ROOT / target).exists()]
    assert not absent, f"{path.name} links to {absent}, which the repo does not hold"


@pytest.mark.parametrize("path", [README, DATA_LICENSES], ids=lambda path: path.name)
def test_wording_stays_neutral(path):
    assert [word for word in FORBIDDEN if word in _text(path).lower()] == []


def test_readme_says_exposure_not_effect():
    assert "exposure, not effect" in _text(README)


def test_readme_says_what_tier_2_is_and_quotes_the_checked_counts():
    """Tier 2, the uploader signal, is on the page and in the check. The README says what it is and is not, and the
    numbers it quotes are the ones crosstalk check compares."""
    text = " ".join(_text(README).split())
    assert "tier 1 and 1b" in text and "tier 1 and 1b only" not in text
    assert "risk signal, not a shared recording" in text
    for _, clips, recordings, _ in check.TIER2:
        assert f"{clips:,}" in text and f"{recordings:,} recordings" in text
    assert f"{len(check.PUBLISHED)} published numbers" in text


def test_readme_counts_splits_and_datasets_as_the_store_does():
    """A judge who counts the Split nodes and their dataset values gets the two numbers the README gives."""
    text = " ".join(_text(README).split())
    datasets = {info.dataset for info in SPLITS.values()}
    assert f"{len(SPLITS)} splits" in text and f"{len(datasets)} `dataset` values" in text


def test_readme_describes_the_query_page_as_shipped():
    """The query page runs Relate in the browser on a proof subgraph. The README links it, and the subgraph's size,
    its ready-made queries and the build's version are the ones the shipped files state."""
    text = " ".join(_text(README).split())
    manifest = json.loads(_text(SUBGRAPH_MANIFEST))
    stated = re.search(r"^version: (\S+)$", _text(RELATE_WASM / "VERSION"), flags=re.M)
    assert stated, "site/vendor/relate-wasm/VERSION names no version"
    assert QUERY_PAGE_URL in text and "(site/query.html)" in text
    assert f"{manifest['node_count']:,} nodes and {manifest['relationship_count']:,} relationships" in text
    assert f"{manifest['ready_made_queries']} ready-made queries" in text
    assert f"relate-wasm {stated.group(1)}" in text
    assert "No in-browser Relate" not in text and "not attempted" not in text   # what the README said before the page
    assert "site/vendor/relate-wasm" in _section(_text(README), "Licence")   # the build keeps Relate's own terms


def test_the_query_page_command_is_the_one_the_page_gives():
    """The page does not run from a file on disk, and its banner says how to serve it. The README gives that same
    command, and the folder the command serves holds the page."""
    line = next((line for line in _commands(_section(_text(README), "Setup and run")) if "http.server" in line), None)
    assert line, "Setup and run has no http.server line for the query page"
    assert f"<code>{line}</code>" in " ".join(_text(QUERY_PAGE).split())
    words = shlex.split(line)
    assert (REPO_ROOT / words[words.index("--directory") + 1] / QUERY_PAGE.name).is_file()


def test_data_licenses_names_every_pinned_dataset():
    text = _text(DATA_LICENSES)
    datasets = {entry["dataset"] for entry in json.loads(_text(REPO_ROOT / "sources.json"))}
    absent = sorted(name for name in datasets if f"`{name}`" not in text)
    assert not absent, f"DATA_LICENSES.md has no row for {absent}"
    assert "crosstalk-v1:" in text   # how an uploader key is made, so anyone can recompute it
