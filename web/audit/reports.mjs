const sources = {input: "Input", ref_1: "Reference 1", ref_2: "Reference 2"};
const dimensionNames = {class: "Class", fold: "Fold"};
const reasonNames = {
  shared_recording: "Shares a recording with a reference",
  absent_from_selected_refs: "ID absent from supplied references",
  missing_id: "Blank input ID",
  not_found: "Input ID marked “Not found”",
  invalid_id: "Invalid input ID",
  out_of_range: "Input ID outside the supported range",
  reference_incomplete: "Reference coverage incomplete",
};

export function groupLabel(row, dimension) {
  const value = dimension === "class" ? row.label : row.fold;
  return value?.trim() ? value : null;
}

export function buildReport(result, coverage, columns) {
  const {rows, summary} = result;
  const complete = summary.unresolved === 0 && !coverage.ref_1.missing && !coverage.ref_2?.missing;
  const totals = {total: rows.length, ...summary, remaining: complete ? rows.length - summary.matched : null};
  const reasons = {};
  const dimensions = [];
  if (columns.label != null) dimensions.push(["class", new Map()]);
  if (columns.fold != null) dimensions.push(["fold", new Map()]);

  for (const row of rows) {
    reasons[row.reason] = (reasons[row.reason] ?? 0) + 1;
    for (const [dimension, counts] of dimensions) {
      const label = groupLabel(row, dimension);
      let group = counts.get(label);
      if (!group) {
        group = {label, total: 0, matched: 0, unresolved: 0, remaining: complete ? 0 : null};
        counts.set(label, group);
      }
      group.total++;
      if (row.status === "match") group.matched++;
      if (row.status === "unresolved") group.unresolved++;
    }
  }

  const groups = {};
  for (const [dimension, counts] of dimensions) {
    groups[dimension] = Array.from(counts.values());
    if (complete) {
      for (const group of groups[dimension]) group.remaining = group.total - group.matched;
    }
  }
  return {schema_version: 1, app_version: "0.1.0", policy: "exact_freesound_id_union", complete, coverage, totals, reasons, groups};
}

function escapeHtml(value) {
  const entities = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"};
  return value.replace(/[&<>"']/g, character => entities[character]);
}

function reportHtml(report) {
  const {complete, totals, coverage, reasons, groups} = report;
  const coverageRows = Object.entries(sources).map(([key, name]) => {
    const stats = coverage[key];
    if (!stats) return "";
    return `<tr><th scope="row">${name}</th><td>${stats.total}</td>
      <td>${stats.usable}</td><td>${stats.missing}</td><td>${stats.distinct}</td><td>${stats.duplicates}</td></tr>`;
  }).join("");
  const reasonRows = Object.entries(reasons).map(([reason, count]) =>
    `<tr><th scope="row">${reasonNames[reason]}</th><td>${count}</td></tr>`).join("");
  const groupTables = Object.entries(groups).map(([dimension, entries]) => {
    const name = dimensionNames[dimension];
    const rows = entries.map(group => {
      const label = group.label === null ? `Missing ${dimension}` : `<bdi>${escapeHtml(group.label)}</bdi>`;
      return `<tr><th scope="row">${label}</th><td>${group.total}</td>
        <td>${group.matched}</td><td>${group.unresolved}</td><td>${group.remaining ?? "Unavailable"}</td></tr>`;
    }).join("");
    return `<table class="groups"><caption>${name} impact</caption>
      <thead><tr><th scope="col">${name}</th><th scope="col">Total</th><th scope="col">Matched</th>
        <th scope="col">Unresolved</th><th scope="col">Remaining</th></tr></thead>
      <tbody>${rows}</tbody></table>`;
  }).join("");

  return `<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Crosstalk audit report</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #fbfaf7; color: #1d1f23; font: 1rem/1.55 system-ui, sans-serif; }
  main { max-width: 62rem; margin: auto; padding: clamp(1rem, 4vw, 3rem); }
  header { padding-block-end: 1.5rem; border-block-end: 2px solid #b4442b; }
  h1 { margin: 0; font-size: clamp(1.75rem, 5vw, 2.6rem); line-height: 1.15; letter-spacing: -.04em; }
  h2 { margin-block: 2rem .5rem; }
  header p { margin-block: .75rem 0; max-width: 55ch; }
  .lede { font-weight: 650; }
  .warning { margin-block: 1.25rem; padding: .9rem 1rem; border-inline-start: .25rem solid #915916;
    background: #ffedc8; color: #573608; }
  dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 9rem), 1fr)); gap: .55rem; }
  dl div { padding-block: .4rem; }
  dt { font-size: .875rem; }
  dd { margin: 0; color: #a83c24; font-size: 1.2rem; font-weight: 700; font-variant-numeric: tabular-nums; }
  table { width: 100%; margin-block: 1.4rem; border-collapse: collapse; table-layout: fixed; background: #fff; }
  caption { padding-block-end: .55rem; text-align: start; font-size: 1.15rem; font-weight: 700; }
  th, td { padding: .55rem .65rem; border-block-end: 1px solid #deded8; overflow-wrap: anywhere; }
  thead { background: #eeeae5; }
  thead th:first-child { width: 33%; }
  .reasons thead th:first-child { width: 75%; }
  th { text-align: start; font-weight: 600; }
  thead th:not(:first-child), td { text-align: end; }
  td { font-variant-numeric: tabular-nums; }
  tbody tr:nth-child(even) { background: #f6f5f1; }
  bdi { white-space: pre-wrap; }
  @media (max-width: 45rem) {
    th, td { padding: .5rem; font-size: .86rem; }
    dl { grid-template-columns: 1fr 1fr; }
    :is(.coverage,.groups) thead { position: absolute; clip-path: inset(50%); height: 1px; width: 1px; overflow: hidden; }
    :is(.coverage,.groups) tbody tr { display: grid; grid-template-columns: 1fr 1fr; gap: 3px 16px; padding: .75rem; }
    :is(.coverage,.groups) tbody th { grid-column: 1 / -1; padding: 0 0 .25rem; font-size: 1rem; }
    :is(.coverage,.groups) td { display: flex; flex-wrap: wrap; gap: 0 .4rem; justify-content: space-between;
      padding: 0; border: none; font-weight: 600; }
    td::before { font-weight: 400; color: #4d525d; }
    .coverage td:nth-child(2)::before { content: "Rows"; }
    .coverage td:nth-child(3)::before { content: "Usable"; }
    .coverage td:nth-child(4)::before { content: "Unusable"; }
    .coverage td:nth-child(5)::before { content: "Distinct"; }
    .coverage td:nth-child(6)::before { content: "Duplicates"; }
    .groups td:nth-child(2)::before { content: "Total"; }
    .groups td:nth-child(3)::before { content: "Matched"; }
    .groups td:nth-child(4)::before { content: "Unresolved"; }
    .groups td:nth-child(5)::before { content: "Remaining"; }
  }
</style>
<main>
  <header>
    <h1>Crosstalk audit report</h1>
    <p class="lede">${totals.matched} of ${totals.total} input rows share a Freesound recording with a supplied reference.</p>
    <p>Matches use exact Freesound IDs in the supplied files. The audio itself was not compared.</p>
  </header>
  ${complete ? "" : `<p class="warning"><strong>Partial results.</strong> Some IDs could not be checked.
    Observed matches still count. Remaining counts are unavailable.</p>`}
  <section aria-labelledby="summary">
    <h2 id="summary">Input summary</h2>
    <dl>
      <div><dt>Unmatched rows</dt><dd>${totals.unmatched}</dd></div>
      <div><dt>Unresolved rows</dt><dd>${totals.unresolved}</dd></div>
      <div><dt>Distinct matched IDs</dt><dd>${totals.distinct}</dd></div>
      <div><dt>Would remain after excluding matches</dt><dd>${totals.remaining ?? "Unavailable"}</dd></div>
    </dl>
  </section>
  <table class="coverage"><caption>Coverage by source</caption>
    <thead><tr><th scope="col">Source</th><th scope="col">Rows</th><th scope="col">Usable IDs</th>
      <th scope="col">Unusable IDs</th><th scope="col">Distinct IDs</th><th scope="col">Duplicates</th></tr></thead>
    <tbody>${coverageRows}</tbody>
  </table>
  <table class="reasons"><caption>Reasons by input row</caption>
    <thead><tr><th scope="col">Reason</th><th scope="col">Rows</th></tr></thead>
    <tbody>${reasonRows}</tbody>
  </table>
  ${groupTables}
</main>
</html>
`;
}

export function exportFile(format, result, report, includeLabels = false) {
  if (format === "csv") {
    const lines = ["row_number,status,reason,matched_refs,duplicate_of"];
    for (const row of result.rows) {
      const refs = ["ref_1", "ref_2"].filter(ref => row.refs.includes(ref)).join("|");
      lines.push(`${row.number},${row.status},${row.reason},${refs},${row.duplicateOf ?? ""}`);
    }
    return {
      blob: new Blob([lines.join("\r\n") + "\r\n"], {type: "text/csv;charset=utf-8"}),
      filename: report.complete ? "review.csv" : "review.partial.csv",
    };
  }

  let groups = report.groups;
  if (includeLabels !== true) {
    groups = Object.fromEntries(Object.entries(groups).map(([dimension, entries]) => {
      let index = 0;
      return [dimension, entries.map(group => ({
        ...group, label: group.label === null ? null : `${dimensionNames[dimension]} ${++index}`,
      }))];
    }));
  }

  if (format === "json") {
    return {
      blob: new Blob([JSON.stringify({...report, groups}, null, 2) + "\n"], {type: "application/json"}),
      filename: "summary.json",
    };
  }
  if (format === "html") {
    return {
      blob: new Blob([reportHtml({...report, groups})], {type: "text/html;charset=utf-8"}),
      filename: "report.html",
    };
  }
  throw new RangeError("Unknown report format");
}
