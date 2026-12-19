"""The pages in a real browser: query.html when Relate or its data does not load, and index.html on a phone.

Each test copies site/ to a temp folder, removes what the case needs removed, and serves the copy from a thread on
127.0.0.1 (the WebAssembly engine needs http, not file). A small driver page, served from the same copy, opens the page
under test in an iframe of the wanted width, waits for it, and posts what it sees back to the server. Headless Chrome
cannot open a window narrower than about 500 px, and an iframe is a viewport of its own, so media queries follow its
width. Tests run offline. Linux CI requires Chromium and process checks.
"""
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from crosstalk.store import REPO_ROOT
from test_export import _browsers

SITE = REPO_ROOT / "site"
DRIVER_RESULT_TIMEOUT_S = 90
EXPLORER_SETTLE_TIMEOUT_MS = 12000

DRIVER = """<!doctype html>
<meta charset="utf-8">
<title>test driver</title>
<body style="margin:0">
<script>
(function () {
  "use strict";
  var q = new URLSearchParams(location.search);
  var mode = q.get("mode"), width = Number(q.get("width")), giveUp = Number(q.get("give_up"));
  var frame = document.createElement("iframe");
  frame.style.cssText = "border:0;display:block;height:900px;width:" + width + "px";
  frame.src = q.get("page");
  document.body.appendChild(frame);
  var sent = false, settledAt = null, began = Date.now();
  function send(result) {
    if (sent) return;
    sent = true;
    fetch("/result", { method: "POST", body: JSON.stringify(result) });
  }
  function line(doc, id) {
    var node = doc.getElementById(id);
    return node ? { text: node.textContent, state: node.getAttribute("data-state") } : null;
  }
  function describe(node) {
    return node.tagName.toLowerCase() + (node.id ? "#" + node.id : "") +
      (typeof node.className === "string" && node.className ? "." + node.className.trim().split(/\\s+/).join(".") : "");
  }
  function layout(doc, win) {
    var view = doc.documentElement.clientWidth, widest = [], escaped = [];
    function scrolled(node) {   // inside a box that scrolls or clips sideways, so it cannot widen the page
      for (var up = node.parentElement; up && up !== doc.body; up = up.parentElement) {
        if (win.getComputedStyle(up).overflowX !== "visible") return true;
      }
      return false;
    }
    Array.prototype.forEach.call(doc.body.querySelectorAll("*"), function (node) {
      if (scrolled(node)) return;
      var right = node.getBoundingClientRect().right + win.scrollX;
      if (right > view + 0.5) widest.push({ el: describe(node), right: Math.round(right) });
    });
    Array.prototype.forEach.call(doc.querySelectorAll("article.path"), function (card) {
      var edge = card.getBoundingClientRect().right;
      Array.prototype.forEach.call(card.querySelectorAll("*"), function (node) {
        var right = node.getBoundingClientRect().right;
        if (node.getClientRects().length && right > edge + 0.5) escaped.push({ el: describe(node), right: Math.round(right) });
      });
    });
    widest.sort(function (a, b) { return b.right - a.right; });
    return { view: view, scroll: doc.documentElement.scrollWidth, cards: doc.querySelectorAll("article.path").length,
             widest: widest.slice(0, 8), escaped: escaped.slice(0, 8) };
  }
  function look() {
    var doc = frame.contentDocument, win = frame.contentWindow;
    if (Date.now() - began > 60000) { send({ timeout: true }); return; }
    if (!doc || doc.readyState !== "complete") { setTimeout(look, 200); return; }
    if (mode === "layout") {
      if (!doc.querySelector("article.path")) { setTimeout(look, 200); return; }
      send(layout(doc, win));
      return;
    }
    var status = line(doc, "status"), explore = line(doc, "explore-status");
    if (!status || !status.state) { setTimeout(look, 200); return; }
    if (settledAt === null) settledAt = Date.now();
    if (explore && explore.state || Date.now() - settledAt > giveUp) {
      send({ status: status, explore: explore, waited_ms: Date.now() - settledAt });
      return;
    }
    setTimeout(look, 200);
  }
  look();
})();
</script>
"""


class _Handler(SimpleHTTPRequestHandler):
    results: "queue.Queue[dict]"

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.results.put(json.loads(body.decode("utf-8")))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


def _copy_site(tmp_path: Path, remove: tuple[str, ...] = ()) -> Path:
    site = tmp_path / "site"
    shutil.copytree(SITE, site)
    for name in remove:
        (site / name).unlink()
    (site / "_driver.html").write_text(DRIVER, encoding="utf-8")
    return site


def _unavailable(reason: str) -> None:
    if os.getenv("CROSSTALK_REQUIRE_BROWSER") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


def _browser() -> str:
    browsers = _browsers()
    if not browsers:
        _unavailable("no Chromium-based browser to render the page")
    return browsers[0]


def _stop(process: subprocess.Popen) -> None:
    """Ends the browser and every process it started. On Windows ending the parent alone leaves its children."""
    if process.poll() is None:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        else:
            process.kill()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=20)
    if sys.platform == "win32":
        _stop_profile_workers(process)


def _stop_profile_workers(browser: subprocess.Popen) -> None:
    """Catch Chrome helpers started after taskkill took its process tree snapshot."""
    try:
        import psutil
    except ImportError:
        return
    profile = next(arg for arg in browser.args if arg.startswith("--user-data-dir="))
    executable = Path(browser.args[0]).name.lower()
    for proc in psutil.process_iter(["name", "cmdline"]):
        args = proc.info["cmdline"] or []
        if (proc.info["name"] or "").lower() != executable or profile not in args:
            continue
        if not any(arg.startswith("--type=") for arg in args):
            continue
        try:
            logging.info("event=stop_browser_worker browser_pid=%d worker_pid=%d", browser.pid, proc.pid)
            proc.kill()
            proc.wait(timeout=5)
        except psutil.NoSuchProcess:
            continue


def _left_running(profile: Path) -> list[int]:
    try:
        import psutil
    except ImportError:
        if os.getenv("CROSSTALK_REQUIRE_BROWSER") == "1":
            pytest.fail("browser process checks require psutil")
        return []
    left = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            if any(str(profile) in part for part in proc.info["cmdline"] or []):
                left.append(proc.info["pid"])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return left


def _drive(tmp_path: Path, site: Path, **params) -> dict:
    browser = _browser()
    handler = type("Handler", (_Handler,), {"results": queue.Queue()})
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(handler, directory=str(site)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = tmp_path / "profile"
    query = "&".join(f"{key}={value}" for key, value in params.items())
    url = f"http://127.0.0.1:{server.server_address[1]}/_driver.html?{query}"
    process = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
                                "--no-default-browser-check", "--disable-extensions", "--window-size=1400,1000",
                                "--hide-scrollbars",   # a phone's scrollbars take no width
                                f"--user-data-dir={profile}", url],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return handler.results.get(timeout=DRIVER_RESULT_TIMEOUT_S)
    except queue.Empty:
        pytest.fail(f"the driver posted nothing in {DRIVER_RESULT_TIMEOUT_S} s from {Path(browser).name}")
    finally:
        _stop(process)
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)
        assert not _left_running(profile), "browser processes left running"


def _query_page(tmp_path: Path, remove: tuple[str, ...] = ()) -> dict:
    site = _copy_site(tmp_path, remove)
    seen = _drive(tmp_path, site, mode="query", width=1280, give_up=EXPLORER_SETTLE_TIMEOUT_MS,
                  page="query.html%23explore")
    assert not seen.get("timeout"), seen
    return seen


def test_control_query_page_loads_in_the_browser(tmp_path):
    seen = _query_page(tmp_path)
    assert seen["status"]["state"] == "ready", seen
    assert seen["status"]["text"].startswith("Ready. relate-wasm"), seen
    assert seen["explore"]["state"] == "ready", seen


@pytest.mark.parametrize("missing", ["vendor/relate-wasm/relate_bg.wasm", "subgraph/nodes.json"])
def test_trace_a_clip_says_it_cannot_start_when_relate_does_not_load(tmp_path, missing):
    seen = _query_page(tmp_path, remove=(missing,))
    assert seen["status"]["state"] == "failed", seen
    explore = seen["explore"]
    assert explore["state"] == "failed", seen
    assert explore["text"] != "Waiting for Relate.", seen
    assert explore["text"].startswith("Not started:") and "could not load Relate or the subgraph" in explore["text"], seen


def test_trace_a_clip_says_it_cannot_start_from_a_file_on_disk(tmp_path):
    browser = _browser()
    site = _copy_site(tmp_path)
    profile = tmp_path / "profile"
    result = subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
                             f"--user-data-dir={profile}", "--dump-dom", (site / "query.html").as_uri() + "#explore"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert not _left_running(profile), "browser processes left running"
    if not result.stdout.strip():
        _unavailable(f"{Path(browser).name} printed no DOM")
    dom = result.stdout
    assert 'id="status"' in dom and 'data-state="from-disk"' in dom.split('id="status"', 1)[1].split(">", 1)[0]
    tag, rest = dom.split('id="explore-status"', 1)[1].split(">", 1)
    assert 'data-state="from-disk"' in tag, tag
    text = rest.split("</p>", 1)[0]
    assert text.startswith("Not started:") and "opened from a file on disk" in text, text


@pytest.mark.parametrize("width", [390, 360])
def test_main_page_fits_a_phone_viewport(tmp_path, width):
    seen = _drive(tmp_path, _copy_site(tmp_path), mode="layout", width=width, page="index.html")
    assert not seen.get("timeout"), seen
    assert seen["cards"] > 0 and seen["view"] == width, seen
    assert seen["scroll"] <= seen["view"], seen
    assert not seen["widest"], seen
    assert not seen["escaped"], seen


def test_main_page_does_not_overflow_at_1280(tmp_path):
    seen = _drive(tmp_path, _copy_site(tmp_path), mode="layout", width=1280, page="index.html")
    assert not seen.get("timeout"), seen
    assert seen["cards"] > 0 and seen["view"] == 1280, seen
    assert seen["scroll"] <= seen["view"] and not seen["widest"] and not seen["escaped"], seen
