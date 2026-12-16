import argparse
import shutil
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT = REPO_ROOT / "web" / "audit"
ROUTE = "/crosstalk/audit/"

DRIVER = r"""<!doctype html>
<meta charset="utf-8">
<title>Audit example test driver</title>
<body style="margin:0">
<script>
const params = new URLSearchParams(location.search);
const frame = document.createElement('iframe');
frame.style.cssText = `border:0;display:block;height:1000px;width:${Number(params.get('width'))}px`;
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

async function exercise() {
  const doc = frame.contentDocument;
  const get = id => doc.getElementById(id);
  const button = get('example-button');
  const status = get('audit-status');
  if (!button || !status) throw new Error(`Audit controls missing at ${frame.src} (${doc.title})`);
  async function until(state) {
    for (let tries = 0; tries < 150; tries++) {
      if (status.dataset.state === state) return;
      await wait(30);
    }
    throw new Error(`Expected ${state}, saw ${status.dataset.state}: ${status.textContent}`);
  }
  if (params.get('missing') === '1') {
    await until('failed');
    return {hidden: get('audit-result').hidden, count: get('result-rows').rows.length,
            retry: button.textContent.trim(), message: status.textContent,
            diagnostics: get('diagnostics')?.hidden === false ? get('events').textContent : ''};
  }
  if (!frame.src.endsWith('#example')) {
    await until('ready');
    button.focus();
    button.click();
  }
  await until('complete');

  const counts = () => ['matched-rows', 'matched-recordings', 'remaining-rows']
    .map(id => Number(get(id).textContent));
  const perRow = () => Array.from(get('result-rows').rows, row => [
    Number(row.cells[0].textContent), row.cells[1].textContent, row.dataset.status,
    Array.from(row.querySelectorAll('[data-reference]'), item => item.dataset.reference),
    row.querySelector('details')?.dataset.duplicateOf ?? null,
  ]);
  const initial = counts();
  const initialRows = perRow();
  const references = [1, 2].map(i => get(`reference-${i}-ids`).textContent.match(/\d+/g));
  const disclosure = get('result-rows').querySelector('summary');
  disclosure.focus();
  disclosure.click();
  const duplicate = disclosure.parentElement.innerText;
  const dimensions = [doc.documentElement.clientWidth, doc.documentElement.scrollWidth];

  get('example-toggle').click();
  await until('complete');
  const changed = counts();
  const changedRows = perRow();
  get('example-toggle').click();
  await until('complete');
  const restored = counts();

  get('reset-button').click();
  await until('ready');
  const reset = [get('audit-result').hidden, get('example-toggle').checked, doc.activeElement.id];
  button.click();
  await until('complete');
  return {initial, initialRows, references, changed, changedRows, restored, duplicate, dimensions, reset, rerun: counts()};
}

frame.addEventListener('load', async () => {
  let result;
  try { result = await exercise(); }
  catch (error) { result = {error: error.message}; }
  await fetch('/result', {method: 'POST', body: JSON.stringify(result)});
}, {once: true});
frame.src = params.get('page');
document.body.append(frame);
</script>
"""


def stage(root):
    return Path(shutil.copytree(AUDIT, root / "crosstalk" / "audit"))


def run_audit(tmp_path, width, fragment=False, missing=None):
    from test_pages_browser import _drive

    root = tmp_path / "site"
    route_dir = stage(root)
    if missing:
        (route_dir / missing).unlink()
    (root / "_driver.html").write_text(DRIVER, encoding="utf-8")
    page = ROUTE + ("%23example" if fragment else "")
    return _drive(tmp_path, root, width=width, page=page, missing=int(bool(missing)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Preview the staged CSV comparison on loopback.")
    parser.add_argument("--port", type=int, default=4185)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copytree(REPO_ROOT / "site", root / "crosstalk")
        stage(root)
        handler = partial(SimpleHTTPRequestHandler, directory=root)
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
            print(f"Preview at http://127.0.0.1:{server.server_port}{ROUTE}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("Preview stopped.")
