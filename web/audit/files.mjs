import {onGroupChange, resetImpact, showImpact} from "./impact.mjs";

const get = id => document.getElementById(id);
const labels = {input: "Input", ref_1: "Reference 1", ref_2: "Reference 2"};
const outcomes = {match: "Match", no_match: "No match", unresolved: "Unresolved"};
const reasons = {
  shared_recording: "This recording appears in the listed references.",
  absent_from_selected_refs: "This ID is absent from the selected references.",
  reference_incomplete: "A reference has unusable IDs, so we can’t rule out a match.",
  missing_id: "The ID is blank.",
  not_found: "The source marks this ID as “Not found”.",
  invalid_id: "The ID contains something other than decimal digits.",
  out_of_range: "The ID is outside the supported range of positive integers."
};
const errors = {
  identical: "This file is identical to the file on the other side. Choose a different file.",
  encoding: "Save the file as UTF-8 CSV and choose it again.",
  file_size: "Choose a file under the 25 MiB limit.",
  total_size: "Choose files that total 50 MiB or less.",
  invalid_header: "Add a header row with named columns.",
  invalid_column: "Choose a different named column for each field.",
  duplicate_header: "This column name appears twice. Rename it or choose another column.",
  empty_csv: "Add at least one data row below the header.",
  invalid_csv: "Check the quotation marks and choose the corrected CSV.",
  invalid_width: "The number of fields differs from the header.",
  too_many_columns: "The file exceeds 128 columns.",
  field_too_long: "A field exceeds 65,536 characters.",
  too_many_rows: "The file exceeds 350,000 data rows.",
  too_many_groups: "The selected column has more than 10,000 groups.",
  empty_reference: "No usable IDs. Check the ID column or choose another list.",
  worker_load: "The file checker could not load. Start over and try again.",
  worker_timeout: "The check timed out. Start over with a smaller file."
};
const number = n => n.toLocaleString("en-US");
const controls = get("file-controls");
const status = get("file-status");
const run = get("run-check");
const result = get("file-result");
const body = get("review-rows");
const exportsPanel = get("export-options");
const downloadStatus = get("download-status");
let downloadUrl;
let downloadButton;
let selectedGroup;
const mappings = new Map();
const events = [];
let runId = 0;
let worker, timeout, onExit;

function stage(state, message, fields = {}) {
  const busy = ["loading", "reading", "running"].includes(state);
  controls.disabled = busy;
  run.disabled = busy || [...mappings.values()].some(value => !value);
  get("cancel-files").hidden = !busy;
  get("back-sample").hidden = busy;
  status.dataset.state = state;
  status.textContent = message;
  events.push({runId, state, ...fields});
  if (events.length > 20) events.shift();
  get("file-diagnostics").hidden = state !== "failed";
  get("file-events").textContent = state === "failed" ? JSON.stringify(events, null, 2) : "";
}

function releaseDownload() {
  if (downloadUrl) URL.revokeObjectURL(downloadUrl);
  downloadUrl = null;
  downloadButton = null;
  downloadStatus.textContent = "";
}

function clearResult() {
  result.hidden = true;
  selectedGroup = null;
  resetImpact();
  releaseDownload();
  get("downloads").open = false;
  get("report-labels").checked = get("report-hashes").checked = false;
  exportsPanel.disabled = true;
  get("row-tools").inert = get("impact").inert = false;
  for (const id of ["previous", "next"]) {
    delete get(id).dataset.offset;
    get(id).disabled = true;
  }
  get("file-prompt").hidden = false;
  get("file-setup").hidden = false;
  body.replaceChildren();
  for (const id of ["file-headline", "file-summary", "page-range"]) get(id).textContent = "";
  get("status-filter").value = "";
  get("ref-filter").value = "";
}

function close() {
  clearTimeout(timeout);
  runId++;
  worker?.terminate();
  worker = null;
  clearResult();
  get("private").hidden = true;
  for (const input of controls.querySelectorAll("input")) input.value = "";
  get("pickers").replaceChildren();
  get("add-reference").hidden = false;
  get("file-diagnostics").open = false;
  get("file-events").textContent = status.textContent = "";
  events.length = 0;
  mappings.clear();
}

function leave(tryExample) {
  close();
  onExit(tryExample);
}

function stop(code) {
  close();
  get("private").hidden = false;
  stage("failed", errors[code] ?? "The check stopped. Start over and try again.", {code});
  controls.disabled = run.disabled = true;
  get("file-reset").focus();
}

function send(type, fields, message) {
  clearTimeout(timeout);
  const attempt = ++runId;
  if (type === "map" || type === "compare") stage(type === "map" ? "reading" : "running", message);
  timeout = setTimeout(() => stop("worker_timeout"), 60000);
  worker.postMessage({type, runId: attempt, ...fields});
}

function picker(role) {
  mappings.set(role, null);
  const block = document.createElement("div");
  block.className = "file-row";
  block.id = "row-" + role;
  const title = document.createElement("label");
  title.htmlFor = "file-" + role;
  title.textContent = labels[role];
  const input = document.createElement("input");
  input.id = title.htmlFor;
  input.type = "file";
  input.accept = ".csv,text/csv";
  const columns = document.createElement("div");
  columns.className = "columns";
  columns.id = "columns-" + role;
  const note = document.createElement("p");
  note.id = "coverage-" + role;
  block.append(title, input, columns, note);
  input.addEventListener("change", () => {
    clearResult();
    mappings.set(role, null);
    columns.replaceChildren();
    note.removeAttribute("role");
    note.textContent = "";
    send("map", {role, file: input.files[0]}, "Reading " + labels[role] + "…");
  });
  columns.addEventListener("change", () => {
    clearResult();
    mappings.set(role, null);
    note.removeAttribute("role");
    note.textContent = "";
    const mapping = {};
    for (const select of columns.querySelectorAll("select")) {
      mapping[select.name] = select.value === "" ? null : Number(select.value);
    }
    send("map", {role, mapping}, "Checking the selected columns…");
  });
  if (role === "ref_2") {
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Remove reference 2";
    remove.className = "text-action";
    remove.addEventListener("click", () => {
      block.remove();
      mappings.delete(role);
      get("add-reference").hidden = false;
      send("map", {role}, "Updating references…");
    });
    block.append(remove);
  }
  get("pickers").append(block);
  return input;
}

function column(role, headers, name, title, index) {
  const label = document.createElement("label");
  label.textContent = title;
  const select = document.createElement("select");
  select.id = name + "-" + role;
  select.name = name;
  select.setAttribute("aria-label", labels[role] + " " + title);
  select.add(new Option(name === "id" ? "Choose a column" : "None", ""));
  headers.forEach((header, i) => {
    const option = new Option(header || "Unnamed column " + (i + 1), String(i));
    option.disabled = !header.trim() || headers.indexOf(header) !== headers.lastIndexOf(header);
    select.add(option);
  });
  select.value = index ?? "";
  label.append(select);
  return label;
}

function showMapping({role, headers, columns, stats}) {
  const container = get("columns-" + role);
  if (!container.childElementCount) {
    container.append(column(role, headers, "id", "Freesound ID", columns.id));
    if (role === "input") {
      const optional = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Class and fold (optional)";
      optional.append(summary, column(role, headers, "label", "Class", null),
        column(role, headers, "fold", "Fold", null));
      container.append(optional);
    }
  }
  mappings.set(role, stats);
  const note = get("coverage-" + role);
  if (!stats) {
    note.textContent = new Set(headers).size !== headers.length
      ? "Repeated column names can’t be selected. Use a unique header."
      : "Choose the column containing Freesound IDs.";
    return;
  }
  note.textContent = number(stats.usable) + " of " + number(stats.total) + " usable · " +
    number(stats.missing) + " missing or invalid · " + number(stats.duplicates) +
    (stats.duplicates === 1 ? " duplicate" : " duplicates");
}

function ready() {
  const partial = [...mappings].some(([role, stats]) => role !== "input" && stats?.missing);
  stage("mapping", partial ? "A reference is incomplete. Rows without a confirmed match will be unresolved." : "");
}

function showPage({rows, offset, total}) {
  const fragment = document.createDocumentFragment();
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.dataset.status = row.status;
    tr.dataset.reason = row.reason;
    tr.insertCell().textContent = number(row.number);
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = outcomes[row.status];
    const reason = document.createElement("p");
    reason.textContent = reasons[row.reason];
    if (row.duplicateOf) reason.textContent += " This ID first appeared on row " + number(row.duplicateOf) + ".";
    details.append(summary, reason);
    tr.insertCell().append(details);
    tr.insertCell().textContent = row.refs.length ? row.refs.map(key => labels[key]).join(", ")
      : row.status === "unresolved" ? "Unknown" : "None";
    fragment.append(tr);
  }
  body.replaceChildren(fragment);
  get("empty-filter").hidden = total !== 0;
  get("page-range").textContent = total ? number(offset + 1) + "–" + number(offset + rows.length) + " of " + number(total) : "0 rows";
  get("previous").hidden = get("next").hidden = !offset && rows.length === total;
  get("previous").disabled = offset === 0;
  get("next").disabled = offset + rows.length >= total;
  get("previous").dataset.offset = String(offset - 50);
  get("next").dataset.offset = String(offset + rows.length);
}

function changePage(offset) {
  exportsPanel.disabled = true;
  get("next").disabled = get("previous").disabled = true;
  send("page", {offset, status: get("status-filter").value, reference: get("ref-filter").value, group: selectedGroup});
}

function showResult(data) {
  const {matched, distinct, unmatched, unresolved} = data.summary;
  const total = matched + unmatched + unresolved;
  get("file-setup").hidden = true;
  get("file-prompt").hidden = true;
  result.hidden = false;
  showImpact(data);
  get("partial-note").hidden = data.complete;
  exportsPanel.disabled = false;
  const title = number(matched) + " of " + number(total) + " rows match";
  get("file-headline").textContent = total === 1
    ? (matched ? "1 row matches" : unresolved ? "1 row unresolved" : "No match for this row")
    : title;
  const summary = [number(distinct) + (distinct === 1 ? " distinct recording." : " distinct recordings.")];
  if (unresolved) {
    summary.push(number(unresolved) + (unresolved === 1 ? " row is unresolved." : " rows are unresolved."));
    if (unmatched) summary.push(number(unmatched) + " without a match.");
  }
  if (data.partial) summary.push("A reference is incomplete. Other matches may exist.");
  else if (!unresolved) {
    summary.push(number(unmatched) + (unmatched === 1 ? " row" : " rows") + " would remain after excluding matches.");
  }
  get("file-summary").textContent = summary.join(" ");
  get("ref-filter").options[2].disabled = !mappings.has("ref_2");
  showPage(data);
  stage(data.partial || unresolved ? "partial" : "complete", get("file-headline").textContent, {count: total});
  get("file-title").focus();
}

function receive({data}) {
  if (data.type === "ready") {
    clearTimeout(timeout);
    stage("idle", "");
    return;
  }
  if (data.runId !== runId) return;
  clearTimeout(timeout);
  if (data.type === "error") {
    clearResult();
    if (!data.role) return stop(data.code);
    if (data.headers) showMapping(data);
    const location = labels[data.role] + (data.record ? ", record " + data.record : "");
    const message = errors[data.code] ?? "Unable to read this file. Choose another CSV.";
    const note = get("coverage-" + data.role);
    note.setAttribute("role", "alert");
    note.textContent = data.record ? "Record " + data.record + ". " + message : message;
    stage("failed", location + ". " + message, {code: data.code});
    return;
  }
  if (data.type === "mapped") {
    showMapping(data);
    ready();
  } else if (data.type === "removed") {
    ready();
  } else if (data.type === "export") {
    const link = document.createElement("a");
    link.download = data.filename;
    downloadUrl = URL.createObjectURL(data.blob);
    link.href = downloadUrl;
    link.click();
    downloadStatus.textContent = "Download requested for " + data.filename + ".";
    get("row-tools").inert = get("impact").inert = false;
    exportsPanel.disabled = false;
    if (document.activeElement === document.body) downloadButton?.focus({preventScroll: true});
    stage(status.dataset.state, "Report prepared.", {code: "export_ready"});
  } else if (data.type === "page") {
    exportsPanel.disabled = false;
    showPage(data);
    stage(status.dataset.state, "Rows updated.", {count: data.total});
    if (!document.activeElement.matches("#status-filter, #ref-filter")) {
      body.querySelector("summary")?.focus();
    }
  } else if (data.type === "result") {
    showResult(data);
  }
}

export function openFiles(exit) {
  onExit = exit;
  get("private").hidden = false;
  get("file-title").focus();
  picker("input");
  picker("ref_1");
  runId++;
  stage("loading", "Preparing the file checker…");
  timeout = setTimeout(() => stop("worker_timeout"), 15000);
  try {
    const session = new Worker("./file-worker.mjs", {type: "module"});
    worker = session;
    session.onmessage = event => { if (worker === session) receive(event); };
    session.onerror = () => { if (worker === session) stop("worker_load"); };
    session.onmessageerror = () => { if (worker === session) stop("worker_message"); };
  } catch {
    stop("worker_load");
  }
}

onGroupChange(group => {
  selectedGroup = group;
  get("status-filter").value = get("ref-filter").value = "";
  changePage(0);
});

exportsPanel.addEventListener("change", releaseDownload);
exportsPanel.addEventListener("click", event => {
  const button = event.target.closest("button[data-format]");
  if (!button || exportsPanel.disabled) return;
  releaseDownload();
  if (button.matches(":focus-visible")) downloadButton = button;
  exportsPanel.disabled = true;
  get("row-tools").inert = get("impact").inert = true;
  downloadStatus.textContent = "Preparing download…";
  const format = button.dataset.format;
  send("export", {format, includeLabels: get("report-labels").checked, includeHashes: get("report-hashes").checked});
  stage(status.dataset.state, "Preparing report.", {code: "export_" + format});
});

get("add-reference").addEventListener("click", () => {
  get("add-reference").hidden = true;
  picker("ref_2").focus();
  ready();
});
run.addEventListener("click", () => send("compare", {}, "Checking your files…"));
get("edit-files").addEventListener("click", () => {
  runId++;
  clearTimeout(timeout);
  clearResult();
  ready();
  get("file-title").focus();
});
for (const id of ["status-filter", "ref-filter"]) get(id).addEventListener("change", () => changePage(0));
for (const id of ["previous", "next"]) {
  get(id).addEventListener("click", event => changePage(Number(event.currentTarget.dataset.offset)));
}
get("file-reset").addEventListener("click", () => leave(false));
get("cancel-files").addEventListener("click", () => {
  stage("cancelled", "Check cancelled.");
  leave(false);
});
get("back-sample").addEventListener("click", () => leave(true));
document.querySelector(".skip").addEventListener("click", event => {
  if (get("private").hidden) return;
  event.preventDefault();
  get("main").focus();
});
window.addEventListener("popstate", () => {
  if (!get("private").hidden) leave(false);
});
window.addEventListener("pagehide", close);
