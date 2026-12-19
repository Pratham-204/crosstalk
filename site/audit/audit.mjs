import "./wave.mjs";
import {openFiles} from "./files.mjs";

const get = id => document.getElementById(id);
const button = get("example-button");
const status = get("audit-status");
const toggle = get("example-toggle");
const downloads = ["download-input", "download-ref-1", "download-ref-2"].map(get);
const events = [];
let worker;
let runId = 0;
let timeout;
let autoRun = location.hash === "#example";

function stage(state, message, fields = {}) {
  status.dataset.state = state;
  status.textContent = message;
  get("cancel").hidden = state !== "running";
  events.push({runId, state, ...fields});
  if (events.length > 20) events.shift();
}

function setDownload(link, csv) {
  if (link.hasAttribute("href")) URL.revokeObjectURL(link.href);
  link.removeAttribute("href");
  if (csv) link.href = URL.createObjectURL(new Blob([csv], {type: "text/csv;charset=utf-8"}));
}

function showIds(number, ids) {
  get("reference-" + number + "-ids").textContent = ids.join("  ·  ");
}

function cell(tr, text) {
  const td = tr.insertCell();
  td.textContent = text;
  return td;
}

function drawRows(rows, compared = false) {
  const body = get(compared ? "result-rows" : "input-rows");
  body.replaceChildren();
  for (const row of rows) {
    const tr = body.insertRow();
    cell(tr, row.number);
    cell(tr, row.id);
    if (!compared) {
      cell(tr, row.label);
      cell(tr, row.fold);
      continue;
    }
    tr.dataset.status = row.status;
    const result = cell(tr, row.status === "match" ? "Match" : "No match");
    if (row.duplicateOf) {
      const details = document.createElement("details");
      details.dataset.duplicateOf = row.duplicateOf;
      const summary = document.createElement("summary");
      summary.textContent = "Duplicate";
      const reason = document.createElement("p");
      reason.textContent = `Same ID as row ${row.duplicateOf}. These two rows count as one recording.`;
      details.append(summary, reason);
      result.append(details);
    }
    const refs = cell(tr, row.refs.length ? "" : "Neither list");
    for (const key of row.refs) {
      const item = document.createElement("span");
      item.dataset.reference = key;
      item.textContent = key === "ref_1" ? "Reference 1" : "Reference 2";
      if (refs.childElementCount) refs.append(document.createElement("br"));
      refs.append(item);
    }
  }
}

function showResults(active) {
  get("entry").hidden = active;
  get("preview-table").hidden = active;
  get("reference-note").hidden = active;
  get("audit-result").hidden = !active;
  get("result-table").hidden = !active;
  get("change").hidden = !active;
  get("table-title").textContent = active ? "Row details" : "Example · Invented IDs";
}

function release() {
  clearTimeout(timeout);
  runId++;
  worker?.terminate();
  worker = null;
  for (const link of downloads) setDownload(link, null);
  get("result-rows").replaceChildren();
}

function fail(code) {
  stage("failed", "The example could not load. Try again or reload this page.", {code});
  get("events").textContent = JSON.stringify(events, null, 2);
  get("diagnostics").hidden = false;
  release();
  showResults(false);
  get("workspace").hidden = true;
  button.textContent = "Try again";
  get("use-files").disabled = true;
  button.disabled = false;
  button.focus();
}

function request(type) {
  const attempt = ++runId;
  clearTimeout(timeout);
  timeout = setTimeout(() => fail("worker_timeout"), 10000);
  if (type === "compare") {
    get("use-files").disabled = true;
    button.disabled = true;
    get("audit-result").hidden = true;
    get("result-table").hidden = true;
    get("result-rows").replaceChildren();
    setDownload(downloads[2], null);
  }
  stage(type === "preview" ? "loading" : "running", "Preparing the example…");
  worker.postMessage({type, runId: attempt, include: toggle.checked});
}

function receive({data}) {
  if (data.runId !== runId) return;
  if (data.type === "progress") {
    stage("running", "Checking the reference lists…", {count: data.count});
    return;
  }
  clearTimeout(timeout);
  if (data.type === "error") return fail(data.code);
  if (data.type === "ready") {
    drawRows(data.rows);
    data.refs.forEach((ids, index) => showIds(index + 1, ids));
    data.files.forEach((csv, index) => setDownload(downloads[index], csv));
    get("workspace").hidden = false;
    get("use-files").disabled = false;
    button.disabled = false;
    stage("ready", "The example is ready.");
    if (autoRun) {
      autoRun = false;
      request("compare");
    }
    return;
  }
  const {matched, distinct, unmatched, unresolved} = data.summary;
  if (unresolved) return fail("incomplete_sample");
  const firstRun = get("change").hidden;
  get("matched-rows").textContent = matched;
  get("total-rows").textContent = data.rows.length;
  get("matched-recordings").textContent = distinct;
  get("recording-label").textContent = distinct === 1 ? "distinct recording" : "distinct recordings";
  get("remaining-rows").textContent = unmatched;
  showIds(2, data.ids);
  setDownload(downloads[2], data.reference);
  drawRows(data.rows, true);
  showResults(true);
  stage("complete", `${matched} of ${data.rows.length} rows match. ${unmatched} rows would remain.`, {matched, distinct, unmatched});
  if (firstRun) get("result-title").focus();
}

function boot() {
  try {
    worker = new Worker("./worker.mjs", {type: "module"});
    worker.onmessage = receive;
    worker.onerror = () => fail("worker_load");
    worker.onmessageerror = () => fail("worker_message");
    request("preview");
  } catch {
    fail("worker_start");
  }
}

function useFiles() {
  if (location.hash) history.replaceState(null, "", location.pathname);
  for (const link of downloads) setDownload(link, null);
  button.disabled = true;
  get("sample").hidden = true;
  openFiles(tryExample => {
    get("sample").hidden = false;
    autoRun = tryExample;
    prepareExample();
    if (!tryExample) get("use-files").focus();
  });
}

get("use-files").addEventListener("click", useFiles);
button.addEventListener("click", () => {
  if (worker) request("compare");
  else location.reload();
});

toggle.addEventListener("change", () => request("compare"));
function prepareExample() {
  if (location.hash) history.replaceState(null, "", location.pathname);
  get("use-files").disabled = false;
  toggle.checked = true;
  get("result-rows").replaceChildren();
  showResults(false);
  if (worker) request("preview");
  else boot();
}

function reset() {
  prepareExample();
  button.disabled = false;
  button.focus();
}
get("reset-button").addEventListener("click", reset);
get("cancel").addEventListener("click", () => {
  stage("cancelled", "Check cancelled.");
  reset();
});
window.addEventListener("pagehide", release);
window.addEventListener("pageshow", event => {
  if (event.persisted) location.reload();
});
if (location.hash === "#files") useFiles();
else boot();
