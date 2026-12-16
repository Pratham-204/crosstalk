import {headersFor, readRows, compare, coverage} from "./match.mjs";
import {buildReport, exportFile, groupLabel} from "./reports.mjs";

const files = new Map();
const maxFile = 25 * 1024 * 1024;
const pageSize = 50;
let result;
let view;

function reject(code) {
  throw Object.assign(new Error(code), {code});
}

function bytes(file) {
  return new Uint8Array(new FileReaderSync().readAsArrayBuffer(file));
}

function read(file, role) {
  if (file.size > maxFile) reject("file_size");
  let total = file.size;
  for (const other of files.values()) total += other.file.size;
  if (total > maxFile * 2) reject("total_size");
  const data = bytes(file);
  for (const [key, other] of files) {
    if (key !== "input" && role !== "input") continue;
    if (other.file.size !== file.size) continue;
    const copy = bytes(other.file);
    if (data.every((value, index) => value === copy[index])) reject("identical");
  }
  try {
    return new TextDecoder("utf-8", {fatal: true}).decode(data);
  } catch {
    reject("encoding");
  }
}

function mapFile({role, file, mapping}) {
  const current = files.get(role);
  files.delete(role);
  if (!file && !mapping) return {type: "removed"};
  const source = file ?? current.file;
  const csv = read(source, role);
  const headers = headersFor(csv);
  const suggested = headers.indexOf("sound_id");
  const columns = mapping ?? {
    id: suggested >= 0 && headers.lastIndexOf("sound_id") === suggested ? suggested : null,
    label: null, fold: null
  };
  const entry = {file: source, headers, columns};
  files.set(role, entry);
  if (columns.id === null) return {type: "mapped", headers, columns};
  const rows = readRows(csv, columns);
  const stats = coverage(rows);
  if (role !== "input" && !stats.usable) reject("empty_reference");
  entry.rows = rows;
  entry.stats = stats;
  return {type: "mapped", headers, columns, stats};
}

function page({status = "", reference = "", group, offset = 0}) {
  if (!offset) {
    const selected = group && result.report.groups[group.dimension][group.index];
    view = !status && !reference && !group ? result.rows : result.rows.filter(row =>
      (!status || row.status === status) && (!reference || row.refs.includes(reference)) &&
      (!group || groupLabel(row, group.dimension) === selected.label));
  }
  const rows = view.slice(offset, offset + pageSize).map(({number, status, reason, refs, duplicateOf}) =>
    ({number, status, reason, refs, duplicateOf}));
  return {rows, offset, total: view.length};
}

function run() {
  const input = files.get("input");
  if (!input?.rows || !files.get("ref_1")?.rows) reject("missing_reference");
  const references = {};
  const sources = {input: input.stats};
  for (const key of ["ref_1", "ref_2"]) {
    const ref = files.get(key);
    if (!ref) continue;
    if (!ref.rows) reject("empty_reference");
    references[key] = ref.rows;
    sources[key] = ref.stats;
  }
  result = compare(input.rows, references);
  result.report = buildReport(result, sources, input.columns);
  const {groups, complete} = result.report;
  const partial = Boolean(sources.ref_1.missing || sources.ref_2?.missing);
  return {type: "result", summary: result.summary, groups, complete, partial, ...page({})};
}

async function download({format, includeLabels, includeHashes}) {
  const current = result;
  if (!current) reject("no_result");
  let report = current.report;
  if (includeHashes && format === "json") {
    const fingerprints = {algorithm: "SHA-256"};
    for (const key of Object.keys(report.coverage)) {
      const digest = await crypto.subtle.digest("SHA-256", bytes(files.get(key).file));
      if (current !== result) return;
      fingerprints[key] = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
    }
    report = {...report, fingerprints};
  }
  return {type: "export", ...exportFile(format, current, report, includeLabels)};
}

self.onmessage = async ({data}) => {
  const {runId, type, role} = data;
  try {
    let response;
    if (type === "map") {
      result = view = null;
      response = mapFile(data);
    } else if (type === "compare") {
      response = run();
    } else if (type === "export") {
      response = await download(data);
      if (!response) return;
    } else if (type === "page") {
      response = {type: "page", ...page(data)};
    } else {
      reject("invalid_request");
    }
    postMessage({runId, role, ...response});
  } catch (error) {
    result = view = null;
    const entry = files.get(role);
    postMessage({type: "error", runId, role, headers: entry?.headers, columns: entry?.columns,
      code: typeof error.code === "string" ? error.code : "file_read", record: error.record ?? 0});
  }
};

postMessage({type: "ready"});
