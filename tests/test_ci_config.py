"""The documented platform support and release checks must run in CI."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
PRIMARY_LINUX = "matrix.os == 'ubuntu-latest' && matrix.python == '3.13'"


def ci_test_job() -> str:
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    return ci.split("\n  test:", 1)[1].split("\n  latest-relate:", 1)[0]


def step(job: str, name: str) -> str:
    start = f"\n      - name: {name}\n"
    assert job.count(start) == 1, f"Expected one CI step named {name}"
    return job.split(start, 1)[1].split("\n      - ", 1)[0]


def test_readme_platforms_match_ci_matrix():
    job = ci_test_job()
    matrix = job.split("\n      matrix:\n        include:\n", 1)[1].split("\n    steps:", 1)[0]
    legs = re.findall(
        r'^          - os: ([\w-]+)\n            python: "([0-9.]+)"\n'
        r"            name: (test \([^)]+\))$",
        matrix,
        re.MULTILINE,
    )
    assert len(legs) == matrix.count("          - ") == 4
    assert len(matrix.splitlines()) == 3 * len(legs)
    assert set(legs) == {
        ("ubuntu-latest", "3.13", "test (ubuntu-latest)"),
        ("macos-latest", "3.13", "test (macos-latest)"),
        ("windows-latest", "3.13", "test (windows-latest)"),
        ("ubuntu-latest", "3.11", "test (ubuntu-latest, Python 3.11)"),
    }
    assert "\n    name: ${{ matrix.name }}\n" in job
    assert "\n    runs-on: ${{ matrix.os }}\n" in job
    assert "\n          python-version: ${{ matrix.python }}\n" in job

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    requirements = next(p for p in readme.split("\n\n") if p.startswith("You need Python "))
    (platforms,) = re.findall(r"\. ([^.]+) work\.", requirements)
    runner_for = {"Windows": "windows-latest", "macOS": "macos-latest", "Linux": "ubuntu-latest"}
    for platform in re.split(r",\s+|\s+and\s+", platforms):
        assert platform in runner_for, f"No CI runner listed for {platform}"
        assert runner_for[platform] in {os for os, _, _ in legs}, platform
    for version in re.findall(r"\bPython ([0-9]+\.[0-9]+)\b", requirements):
        assert version in {python for _, python, _ in legs}, version


def test_linux_leg_requires_the_browser():
    job = ci_test_job()
    install = step(job, "Install browser process checks")
    assert "        if: runner.os == 'Linux'" in install.splitlines()
    assert "        run: python -m pip install psutil" in install.splitlines()
    tests = step(job, "Tests")
    assert "        env:\n          CROSSTALK_REQUIRE_BROWSER: ${{ runner.os == 'Linux' && '1' || '0' }}" in tests
    assert '        run: pytest -q -m "not live" -rA' in tests.splitlines()
    assert all(not line.lstrip().startswith("if:") for line in tests.splitlines())
    assert "continue-on-error:" not in job


def test_ci_runs_the_full_check():
    job = ci_test_job()
    check = step(job, "Check the shipped store")
    assert f"        if: {PRIMARY_LINUX}" in check.splitlines()
    assert (
        "        run: crosstalk check --store data/crosstalk.rl"
        " --expected oracle/expected.json --unions oracle/model_unions.json"
    ) in check.splitlines()
    assert job.count("run: crosstalk check ") == 1
    assert "continue-on-error:" not in job


def test_pages_waits_for_ci():
    pages = (WORKFLOWS / "pages.yml").read_text(encoding="utf-8")
    triggers, jobs = pages.split("\njobs:\n", 1)
    assert "\non:\n  workflow_run:\n    workflows: [CI]\n    types: [completed]\n    branches: [main]\n" in triggers
    package, deploy = jobs.split("\n  deploy:\n", 1)
    package_gate = package.split("\n    runs-on:", 1)[0]
    assert "    if: >-\n" in package_gate
    assert "github.event.workflow_run.conclusion == 'success' &&" in package_gate
    assert "    needs: package" in deploy.splitlines()
    assert "\n    concurrency:\n      group: pages\n      cancel-in-progress: false\n" in deploy
