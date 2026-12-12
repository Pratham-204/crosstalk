"""The main page and the README point at the query page's "Trace a clip" explorer, and that explorer exists."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPLORER = 'href="query.html#explore"'


def _text(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def test_the_main_page_links_the_explorer_and_the_explorer_is_there():
    main = _text("site/index.html")
    assert main.count(EXPLORER) == 1
    assert main.count('href="query.html"') == 1, "the plain link to the query page stays the only one"
    page = _text("site/query.html")
    assert '<section id="explore"' in page and ">Trace a clip<" in page


def test_the_readme_names_the_explorer_the_page_has():
    readme = " ".join(_text("README.md").split())
    assert "Trace a clip" in readme
    assert "(https://pratham-204.github.io/crosstalk/query.html#explore)" in readme
    assert ">Trace a clip<" in _text("site/query.html")
