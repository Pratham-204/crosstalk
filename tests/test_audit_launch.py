"""Exercise the same tree that Pages publishes under the repository prefix."""
import re
import shutil

import pytest

from audit_browser import REPO_ROOT
from test_pages_browser import _drive

SITE = REPO_ROOT / "site"

DRIVER = r"""<!doctype html>
<iframe width="WIDTH" height="568" src="/crosstalk/"></iframe>
<script>
const frame = document.querySelector("iframe");
const doc = () => frame.contentDocument;
async function visit(fragment) {
  const link = doc().querySelector('a[href$="/#' + fragment + '"]');
  if (!link) throw Error("Missing " + fragment + " link");
  const rect = link.getBoundingClientRect();
  if (!rect.width || rect.bottom > frame.clientHeight || rect.right > frame.clientWidth)
    throw Error(fragment + " link outside the first screen");
  await new Promise(resolve => {
    frame.onload = resolve;
    link.click();
  });
  if (frame.contentWindow.location.pathname !== "/crosstalk/audit/") throw Error("Wrong audit path");
}
async function waitFor(selector) {
  for (let i = 0; i < 200; i++) {
    const el = doc().querySelector(selector);
    if (el && el.checkVisibility()) return el;
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  throw Error("Never saw " + selector);
}
async function check() {
  await visit("files");
  await waitFor("#file-controls:enabled");
  const ready = doc().querySelectorAll('input[type="file"]').length;
  const hash = frame.contentWindow.location.hash;
  doc().getElementById("file-reset").click();
  const example = doc().getElementById("example-button");
  if (example.disabled) await waitFor("#example-button:enabled");
  example.click();
  await waitFor("#result-title");
  await waitFor("#result-rows tr");
  await waitFor("#download-input[href]");
  await new Promise(resolve => {
    frame.onload = resolve;
    frame.src = "/crosstalk/";
  });
  await visit("example");
  const headline = await waitFor("#result-title");
  return {ready, hash, headline: headline.innerText.replace(/\s+/g, " ")};
}
window.onload = () => check().catch(error => ({error: error.message})).then(result =>
  fetch("/result", {method: "POST", body: JSON.stringify(result)})
);
</script>
"""


@pytest.mark.parametrize("width", [320, 1280])
def test_homepage_launches_both_checks_without_explorer(tmp_path, width):
    root = tmp_path / "root"
    site = shutil.copytree(SITE, root / "crosstalk")
    (site / "query.html").unlink()
    shutil.rmtree(site / "vendor" / "relate-wasm")
    (root / "_driver.html").write_text(DRIVER.replace("WIDTH", str(width)), encoding="utf-8")
    assert _drive(tmp_path, root) == {"ready": 2, "hash": "", "headline": "3 of 5 rows match"}


def test_audit_bundle_is_self_contained():
    audit = SITE / "audit"
    html = (audit / "index.html").read_text(encoding="utf-8")
    assert 'http-equiv="Content-Security-Policy"' in html
    for rule in ("default-src 'none'", "script-src 'self'", "worker-src 'self'", "connect-src 'none'"):
        assert rule in html
    files = {p.relative_to(audit).as_posix() for p in audit.rglob("*") if p.is_file()}
    assert files == {
        "index.html", "mark.svg", "audit.css", "files.css", "audit.mjs", "files.mjs",
        "wave.mjs", "worker.mjs", "file-worker.mjs", "reports.mjs", "impact.mjs",
        "match.mjs", "sample.mjs", "vendor/csv-parse/sync.mjs", "vendor/csv-parse/LICENSE",
    }
    targets = re.findall(r'<(?:script|link|img)\b[^>]*(?:src|href)="([^"]+)"', html)
    for module in audit.glob("*.mjs"):
        targets.extend(re.findall(r'''(?:\bfrom\s+|\bimport\s+|new Worker\()["']([^"']+)''',
                                  module.read_text(encoding="utf-8")))
    for css in audit.glob("*.css"):
        assert not re.search(r"@import|url\(", css.read_text(encoding="utf-8"))
    for target in targets:
        assert target.startswith("./") and target[2:] in files, target
        assert (audit / target).stat().st_size > 0, target
