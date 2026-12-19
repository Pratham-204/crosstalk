"""The deploy job must publish the revision tested on main, never a PR artifact."""
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def test_ci_requires_browser_checks_on_linux():
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    tests = ci.split("  latest-relate:", 1)[0]
    assert "CROSSTALK_REQUIRE_BROWSER:" in tests
    assert "runner.os == 'Linux'" in tests
    assert "pip install psutil" in tests
    assert 'pytest -q -m "not live"' in tests
    assert "continue-on-error" not in tests


def test_pages_waits_for_the_current_successful_main_push():
    pages = (WORKFLOWS / "pages.yml").read_text(encoding="utf-8")
    assert "workflow_run:" in pages and "workflows: [CI]" in pages
    assert "types: [completed]" in pages and "branches: [main]" in pages
    assert "workflow_dispatch:" not in pages and "  push:" not in pages
    assert "cancel-in-progress: false" in pages
    gate, upload = pages.split("uses: actions/checkout@", 1)
    for condition in (
        "workflow_run.conclusion == 'success'",
        "workflow_run.event == 'push'",
        "workflow_run.head_branch == 'main'",
        "workflow_run.head_repository.full_name == github.repository",
        "workflow_run.path == '.github/workflows/ci.yml'",
        "workflow_run.head_sha == github.sha",
    ):
        assert condition in gate
    assert "ref: ${{ github.event.workflow_run.head_sha }}" in upload
    assert "path: site" in upload
    assert "download-artifact" not in pages
    assert upload.index("upload-pages-artifact@") < upload.index("git/ref/heads/main") < upload.index("deploy-pages@")
