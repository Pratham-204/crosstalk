"""Keep the public reference understandable without the original project plan."""
import re
import subprocess
from pathlib import Path

from crosstalk import cli

ROOT = Path(__file__).resolve().parents[1]
OLD_TERMS = re.compile(
    rb"\bjudge\b|\bhackathon\b|\bdevpost\b|\borganizer\b|\bsubmission\b|\bend-of-build\b|"
    rb"\blane\s+[ab]\b|\bmy\s+call\b|\bdesign\s+s\d+",
    re.IGNORECASE,
)


def test_no_contest_words_in_tracked_text():
    paths = subprocess.check_output(
        ["git", "ls-files", "-z", "--", ".", ":!README.md", ":!tests/test_readme.py",
         ":!DATA_LICENSES.md", ":!LICENSE", ":!site/vendor/"],
        cwd=ROOT,
    )
    hits = []
    for name in paths.decode().split("\0"):
        if not name:
            continue
        with (ROOT / name).open("rb") as source:
            if b"\0" in source.read(8192):
                continue
            source.seek(0)
            for number, line in enumerate(source, 1):
                if match := OLD_TERMS.search(line):
                    hits.append(f"{name}:{number} {match[0].decode()}")
    assert not hits, "\n".join(hits)


def test_cli_docstring_names_every_command():
    examples = re.findall(r"^ +crosstalk ([a-z-]+)\b", cli.__doc__, re.MULTILINE)
    assert set(examples) == set(cli.COMMANDS)
