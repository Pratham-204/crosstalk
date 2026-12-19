import {parse} from "./vendor/csv-parse/sync.mjs";

const MAX_ROWS = 350_000;
const MAX_COLUMNS = 128;
const MAX_FIELD_LENGTH = 65_536;
const MAX_GROUPS = 10_000;
const MAX_ID = "9223372036854775807";

class AuditError extends Error {
  constructor(code, record = 0) {
    super(code);
    this.code = code;
    this.record = record;
  }
}

function selectedColumns(header, mapping) {
  if (mapping === undefined) {
    const id = header.indexOf("sound_id");
    if (id === -1) throw new AuditError("invalid_header");
    const label = header.indexOf("class");
    const fold = header.indexOf("fold");
    mapping = {id, label: label === -1 ? null : label, fold: fold === -1 ? null : fold};
  }

  if (mapping === null || typeof mapping !== "object" || mapping.id == null) {
    throw new AuditError("invalid_column");
  }
  const {id, label = null, fold = null} = mapping;
  const indexes = [id, label, fold].filter(index => index !== null);
  if (new Set(indexes).size !== indexes.length) throw new AuditError("invalid_column");
  for (const index of indexes) {
    if (!Number.isInteger(index) || index < 0 || index >= header.length || !header[index].trim()) {
      throw new AuditError("invalid_column");
    }
    if (header.indexOf(header[index]) !== header.lastIndexOf(header[index])) {
      throw new AuditError("duplicate_header");
    }
  }
  return {id, label, fold, indexes};
}

function fieldTooLong(field) {
  if (field.length <= MAX_FIELD_LENGTH) return false;
  let length = 0;
  for (const _ of field) {
    if (++length > MAX_FIELD_LENGTH) return true;
  }
  return false;
}

function readId(field = "") {
  const value = field.trim();
  if (!value) return {id: null, reason: "missing_id"};
  if (value === "Not found") return {id: null, reason: "not_found"};
  if (!/^\d+$/.test(value)) return {id: null, reason: "invalid_id"};
  const id = value.replace(/^0+(?=\d)/, "");
  if (id === "0" || id.length > MAX_ID.length || (id.length === MAX_ID.length && id > MAX_ID)) {
    return {id: null, reason: "out_of_range"};
  }
  return {id, reason: undefined};
}

function trackGroup(groups, value, record) {
  if (!value?.trim()) return;
  groups.add(value);
  if (groups.size > MAX_GROUPS) throw new AuditError("too_many_groups", record);
}

function parseCsv(csv, mapping, headerOnly) {
  let header;
  let selected;
  let values = [];
  const rows = [];
  const labels = new Set();
  const folds = new Set();
  const recordNumber = () => header ? rows.length + 1 : 0;

  try {
    parse(csv, {
      bom: true,
      record_delimiter: ["\r\n", "\n", "\r"],
      relax_column_count: true,
      to: headerOnly ? 1 : undefined,
      max_record_size: MAX_FIELD_LENGTH * 4,
      cast(field, {index}) {
        const record = recordNumber();
        if (record > MAX_ROWS) throw new AuditError("too_many_rows", record);
        if (index >= MAX_COLUMNS) throw new AuditError("too_many_columns", record);
        if (fieldTooLong(field)) throw new AuditError("field_too_long", record);
        if (!header || selected.indexes.includes(index)) values[index] = field;
        // The parser counts string casts toward its byte limit. Keep the limit per field.
        return field === "";
      },
      on_record(fields) {
        if (!header) {
          header = values;
          if (!header.some(name => name.trim())) throw new AuditError("invalid_header");
          if (!headerOnly) selected = selectedColumns(header, mapping);
        } else {
          const number = recordNumber();
          const blank = fields.length === 1 && fields[0];
          if (fields.length !== header.length && !blank) throw new AuditError("invalid_width", number);
          const label = selected.label === null ? undefined : values[selected.label];
          const fold = selected.fold === null ? undefined : values[selected.fold];
          trackGroup(labels, label, number);
          trackGroup(folds, fold, number);
          rows.push({number, ...readId(values[selected.id]), label, fold});
        }
        values = [];
        return null;
      },
    });
  } catch (error) {
    if (error instanceof AuditError) throw error;
    const code = error?.code === "CSV_MAX_RECORD_SIZE" ? "field_too_long" : "invalid_csv";
    throw new AuditError(code, recordNumber());
  }

  if (!header) throw new AuditError("invalid_header");
  if (headerOnly) return header;
  if (!rows.length) throw new AuditError("empty_csv");
  return rows;
}

export function headersFor(csv) {
  return parseCsv(csv, undefined, true);
}

export function readRows(csv, mapping) {
  return parseCsv(csv, mapping, false);
}

export function coverage(rows) {
  const ids = new Set();
  let usable = 0;
  for (const row of rows) {
    if (row.id) {
      ids.add(row.id);
      usable++;
    }
  }
  return {total: rows.length, usable, missing: rows.length - usable, duplicates: usable - ids.size, distinct: ids.size};
}

export function compare(input, references) {
  const byRecording = new Map();
  const entries = Object.entries(references);
  if (!entries.length) throw new AuditError("missing_reference");
  let incomplete = false;
  for (const [key, records] of entries) {
    const ids = new Set();
    for (const row of records) {
      if (row.id) ids.add(row.id);
      else incomplete = true;
    }
    if (!ids.size) throw new AuditError("empty_reference");
    for (const id of ids) {
      if (!byRecording.has(id)) byRecording.set(id, []);
      byRecording.get(id).push(key);
    }
  }
  const first = new Map();
  let usable = 0;
  const summary = {matched: 0, distinct: 0, unmatched: 0, unresolved: 0, duplicates: 0};
  const rows = input.map(row => {
    const duplicateOf = first.get(row.id);
    if (row.id) {
      usable++;
      if (duplicateOf === undefined) first.set(row.id, row.number);
      else summary.duplicates++;
    }
    const refs = byRecording.get(row.id) ?? [];
    if (refs.length) {
      summary.matched++;
      if (duplicateOf === undefined) summary.distinct++;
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
  if (matched + unmatched + unresolved !== input.length || first.size + duplicates !== usable) {
    throw new AuditError("inconsistent_totals");
  }
  return {rows, summary};
}
