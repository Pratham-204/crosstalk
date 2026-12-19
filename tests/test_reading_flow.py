import pytest

from test_pages_browser import _copy_site, _drive

DRIVER = """<!doctype html>
<iframe width="390" height="844" src="index.html"></iframe>
<script>
const frame = document.querySelector("iframe");
function visit(path) {
  return new Promise(resolve => {
    frame.onload = resolve;
    frame.src = path;
  });
}
function visible(el) {
  return Boolean(el && el.checkVisibility());
}
async function read() {
  const doc = () => frame.contentDocument;
  const one = selector => doc().querySelector(selector);
  const seen = {
    intro: doc().body.innerText,
    rawTables: [...doc().querySelectorAll("table")].filter(visible).length
  };
  await visit("index.html?linked#matrix");
  seen.matrix = visible(one("#matrix-table"));
  await visit("index.html#published");
  seen.published = visible(one("#published-table"));
  await visit("index.html?linked#worked");
  seen.worked = visible(one("#worked-paths")) && !one("iframe");
  seen.source = one("#worked-paths .source .id").innerText;
  const trace = one('a[href="TRACE_LINK"]');
  seen.trace = trace.innerText;
  await new Promise(resolve => {
    frame.onload = resolve;
    trace.click();
  });
  seen.target = doc().location.pathname + doc().location.hash;
  for (let i = 0; i < 150 && !one(".pair"); i++) {
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  const pair = one('[data-benchmark="esc50"][data-training="fsd50k_train"]');
  seen.introPair = pair && pair.getBoundingClientRect().bottom <= frame.clientHeight;
  seen.editorBefore = visible(one("#cypher"));
  pair.click();
  seen.count = one("#explore-meta").dataset.rows;
  one("#explore-clips button").click();
  seen.path = visible(one("#explore-graph"));
  seen.summary = one("#explore-path-meta").innerText;
  one("#explore-open").click();
  seen.editorAfter = visible(one("#cypher"));
  seen.answer = visible(one("#result-table tbody tr"));
  return seen;
}
window.onload = () => read().catch(error => ({error: error.message})).then(seen =>
  fetch("/result", {method: "POST", body: JSON.stringify(seen)})
);
</script>
"""


@pytest.mark.parametrize("target, label", [("query.html#explore", "Explorer"), ("query.html", "Trace a clip")])
def test_reader_can_trace_a_finding_before_opening_the_query_editor(tmp_path, target, label):
    site = _copy_site(tmp_path)
    (site / "_driver.html").write_text(DRIVER.replace("TRACE_LINK", target), encoding="utf-8")
    seen = _drive(tmp_path, site)
    assert "error" not in seen, seen
    assert seen["worked"] and seen["trace"] == label
    assert seen["target"].endswith("/" + target)
    assert seen["rawTables"] == 0
    assert "ESC-50" in seen["intro"] and "399" in seen["intro"] and "2,000" in seen["intro"]
    assert seen["matrix"] and seen["published"] and seen["introPair"]
    assert not seen["editorBefore"]
    assert seen["count"] == "399" and seen["path"]
    assert seen["source"] == "Freesound recording 101336"
    assert seen["source"] in seen["summary"]
    assert all(name in seen["summary"] for name in ("ESC-50", "FSD50K train", "WavCaps Freesound"))
    assert seen["editorAfter"] and seen["answer"]
