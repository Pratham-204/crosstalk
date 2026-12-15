import {parse} from "./vendor/csv-parse/sync.mjs";

export function readRows(csv) {
  const [header, ...rows] = parse(csv, {bom: true, relax_column_count: true});
  const at = header?.indexOf("sound_id");
  if (!rows.length || at < 0 || at !== header.lastIndexOf("sound_id")) {
    throw new Error("invalid_header");
  }
  const label = header.indexOf("class");
  const fold = header.indexOf("fold");
  return rows.map((fields, index) => {
    if (fields.length !== header.length && !(fields.length === 1 && fields[0] === "")) {
      throw new Error("invalid_width");
    }
    const value = (fields[at] ?? "").trim();
    const id = value.replace(/^0+(?=\d)/, "");
    let reason;
    if (!value) reason = "missing_id";
    else if (value === "Not found") reason = "not_found";
    else if (!/^\d+$/.test(value)) reason = "invalid_id";
    else if (id === "0" || id.length > 19 || (id.length === 19 && id > "9223372036854775807")) {
      reason = "out_of_range";
    }
    return {number: index + 1, id: reason ? null : id, reason, label: fields[label], fold: fields[fold]};
  });
}

export function compare(input, references) {
  const byRecording = new Map();
  if (!Object.keys(references).length) throw new Error("missing_reference");
  let incomplete = false;
  for (const [key, records] of Object.entries(references)) {
    const ids = new Set(records.map(row => row.id));
    if (ids.delete(null)) incomplete = true;
    if (!ids.size) throw new Error("empty_reference");
    for (const id of ids) {
      if (!byRecording.has(id)) byRecording.set(id, []);
      byRecording.get(id).push(key);
    }
  }
  const first = new Map();
  const summary = {matched: 0, distinct: 0, unmatched: 0, unresolved: 0, duplicates: 0};
  const rows = input.map(row => {
    const duplicateOf = first.get(row.id);
    if (duplicateOf) summary.duplicates++;
    else if (row.id) first.set(row.id, row.number);
    const refs = byRecording.get(row.id) ?? [];
    if (refs.length) {
      summary.matched++;
      if (!duplicateOf) summary.distinct++;
      return {...row, duplicateOf, refs, status: "match", reason: "shared_recording"};
    }
    if (!row.id || incomplete) {
      summary.unresolved++;
      return {...row, duplicateOf, refs, status: "unresolved", reason: row.reason ?? "reference_incomplete"};
    }
    summary.unmatched++;
    return {...row, duplicateOf, refs, status: "no_match", reason: "absent_from_selected_refs"};
  });
  const {matched, unmatched, unresolved, duplicates} = summary;
  if (matched + unmatched + unresolved !== input.length ||
      first.size + duplicates !== input.filter(row => row.id).length) {
    throw new Error("inconsistent_totals");
  }
  return {rows, summary};
}
