// The query page: Cypher on a proof subgraph, answered in the browser by Relate's WebAssembly build.
// It asks for the engine under vendor/relate-wasm/ and the four JSON files under subgraph/, all from this origin,
// and for nothing else. Every string goes in through textContent. Statements a visitor types run read-only.
(function () {
  "use strict";
  var RELATE_WASM = "1.6.0";           // the version in vendor/relate-wasm/VERSION
  var ROW_CAP = 200;                   // rows the table shows; the row count is always the full count
  var STATEMENT_TIMEOUT_MS = 20000;    // a runaway statement ends with an error and the page stays usable
  var ENGINE = "vendor/relate-wasm/relate.js";
  var DATA = ["subgraph/manifest.json", "subgraph/nodes.json", "subgraph/relationships.json", "subgraph/queries.json"];
  var NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;
  var RUN_ID = Date.now().toString(36) + "-" + Math.random().toString(16).slice(2, 8);

  var statusLine = document.getElementById("status");
  var fromDisk = document.getElementById("from-disk");
  var ui = document.getElementById("query-ui");
  var box = document.getElementById("cypher");
  var runButton = document.getElementById("run");
  var meta = document.getElementById("result-meta");
  var note = document.getElementById("result-note");
  var errorBox = document.getElementById("result-error");
  var table = document.getElementById("result-table");
  var readyList = document.getElementById("ready-list");
  var db = null;

  // One JSON line per step, with this page load's run id. Never the statement text or a result row.
  function log(event, fields) {
    var record = { ts: new Date().toISOString(), run_id: RUN_ID, stage: "query_page", event: event };
    Object.keys(fields || {}).forEach(function (key) { record[key] = fields[key]; });
    console.info(JSON.stringify(record));
  }
  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (key === "text") node.textContent = attrs[key];
      else if (key === "className") node.className = attrs[key];
      else node.setAttribute(key, attrs[key]);
    });
    (children || []).forEach(function (child) { if (child) node.appendChild(child); });
    return node;
  }
  function fmt(n) { return Number(n).toLocaleString("en-US"); }
  function ms(n) { return n < 10 ? n.toFixed(1) + " ms" : n < 1000 ? Math.round(n) + " ms" : (n / 1000).toFixed(1) + " s"; }
  function setStatus(text, state) {
    statusLine.textContent = text;
    statusLine.className = state === "failed" ? "status failed" : "status";
    statusLine.setAttribute("data-state", state);
  }
  // Tells "Trace a clip" (explore.js) that the page will never be ready, and why, so it does not wait for ever.
  function notReady(state, detail) {
    window.dispatchEvent(new CustomEvent("crosstalk:not-ready", { detail: { state: state, detail: detail, log: log } }));
  }
  function fail(text, error, detail) {
    log("load_failed", { error: String(error && error.message || error || text).slice(0, 300) });
    setStatus(text, "failed");
    notReady("failed", detail);
  }

  if (location.protocol === "file:") {
    // A page opened from disk cannot load the engine or the data. Say where it runs, and show no box.
    fromDisk.hidden = false;
    setStatus("Not loaded: this copy was opened from a file on disk.", "from-disk");
    log("from_disk", {});
    notReady("from-disk", "");
    return;
  }

  // Loading -----------------------------------------------------------------------------------------------------------
  function getJson(path) {
    return fetch(path).then(function (response) {
      if (!response.ok) throw new Error(path + " answered " + response.status);
      return response.json();
    });
  }
  function checked(name) {
    if (!NAME.test(name)) throw new Error("unexpected name in the subgraph files: " + String(name).slice(0, 40));
    return name;
  }
  // Runs a loading statement and returns its stats. An engine error stops the load.
  function load(statement, rows) {
    var envelope = JSON.parse(db.execute(statement, JSON.stringify({ rows: rows }), null));
    if (envelope.error) throw new Error(envelope.error);
    return envelope.stats;
  }
  // Rows grouped by which of their columns hold a value, so a statement never sets a property to null.
  function byShape(rows, from) {
    var shapes = {};
    rows.forEach(function (row) {
      var present = [];
      for (var at = from; at < row.length; at++) if (row[at] !== null) present.push(at);
      var key = present.join(",");
      (shapes[key] = shapes[key] || { columns: present, rows: [] }).rows.push(row);
    });
    return Object.keys(shapes).map(function (key) { return shapes[key]; });
  }
  function properties(columns, shape, offset) {
    return shape.columns.map(function (at) { return checked(columns[at - offset]) + ": r[" + at + "]"; }).join(", ");
  }
  function build(nodes, relationships) {
    var created = { nodes: 0, relationships: 0 };
    Object.keys(nodes).forEach(function (label) {
      var tableOf = nodes[label];
      load("CREATE INDEX FOR (n:" + checked(label) + ") ON (n." + checked(tableOf.key) + ")", []);
      byShape(tableOf.rows, 0).forEach(function (shape) {
        var stats = load("UNWIND $rows AS r CREATE (:" + label + " {" + properties(tableOf.columns, shape, 0) + "})",
                         shape.rows);
        created.nodes += stats.nodes_created;
      });
    });
    Object.keys(relationships).forEach(function (kind) {
      var tableOf = relationships[kind];
      var start = "(a:" + checked(tableOf.from) + " {" + checked(nodes[tableOf.from].key) + ": r[0]})";
      var end = "(b:" + checked(tableOf.to) + " {" + checked(nodes[tableOf.to].key) + ": r[1]})";
      byShape(tableOf.rows, 2).forEach(function (shape) {
        var props = properties(tableOf.columns, shape, 2);
        var stats = load("UNWIND $rows AS r MATCH " + start + " MATCH " + end + " CREATE (a)-[:" + checked(kind) +
                         (props ? " {" + props + "}" : "") + "]->(b)", shape.rows);
        created.relationships += stats.relationships_created;
      });
    });
    return created;
  }
  function count(statement) {
    var envelope = JSON.parse(db.execute(statement, null, { readOnly: true }));
    if (envelope.error) throw new Error(envelope.error);
    return envelope.rows[0].n;
  }

  // Running a statement -----------------------------------------------------------------------------------------------
  function cell(value) {
    if (value === null || value === undefined) return el("td", { className: "null", text: "null" });
    if (typeof value === "number") return el("td", { className: "num", text: String(value) });
    if (typeof value === "object") return el("td", { text: JSON.stringify(value) });
    return el("td", { text: String(value) });
  }
  function showRows(envelope) {
    var columns = envelope.columns || [];
    var rows = envelope.rows || [];
    table.replaceChildren();
    if (!columns.length) return;
    table.appendChild(el("thead", {}, [el("tr", {}, columns.map(function (name) { return el("th", { text: name }); }))]));
    var body = el("tbody");
    rows.slice(0, ROW_CAP).forEach(function (row) {
      body.appendChild(el("tr", {}, columns.map(function (name) { return cell(row[name]); })));
    });
    table.appendChild(body);
  }
  function showError(lead, detail) {
    table.replaceChildren();
    errorBox.textContent = detail ? lead + "\n\n" + detail : lead;
    errorBox.hidden = false;
  }
  function run() {
    var statement = box.value.replace(/[;\s]+$/, "");
    errorBox.hidden = true;
    meta.textContent = "";
    meta.removeAttribute("data-rows");
    meta.removeAttribute("data-ms");
    if (!statement.trim()) { showError("Type a statement first, or choose a ready-made query."); return; }
    var started = performance.now(), envelope;
    try {
      envelope = JSON.parse(db.execute(statement, null, { readOnly: true }));
    } catch (error) {
      // The engine itself stopped (a trap). The instance cannot be used again.
      log("statement_trapped", { error: String(error && error.message || error).slice(0, 300) });
      runButton.disabled = true;
      showError("Relate stopped while running this statement. Reload the page to start again.",
                String(error && error.message || error));
      return;
    }
    var elapsed = performance.now() - started;
    if (envelope.error) {
      var writes = /read access mode|read-only|read only/i.test(envelope.error);
      log("statement_refused", { ms: Math.round(elapsed), write: writes, chars: statement.length });
      showError(writes ? "This page only reads the graph, so a statement that writes does not run."
                       : "Relate could not run this statement.", envelope.error);
      meta.textContent = "No result.";
      meta.setAttribute("data-rows", "error");
      return;
    }
    var total = (envelope.rows || []).length;
    showRows(envelope);
    meta.textContent = (total > ROW_CAP ? "Showing the first " + ROW_CAP + " of " + fmt(total) + " rows"
                                        : fmt(total) + (total === 1 ? " row" : " rows")) + " in " + ms(elapsed) + ".";
    meta.setAttribute("data-rows", String(total));
    meta.setAttribute("data-ms", elapsed.toFixed(1));
    log("statement_ran", { rows: total, shown: Math.min(total, ROW_CAP), ms: Math.round(elapsed), chars: statement.length });
  }

  // What the explorer (explore.js) is handed: a read-only call with parameters, and a way to fill the box.
  function read(statement, params) {
    return JSON.parse(db.execute(statement, params ? JSON.stringify(params) : null, { readOnly: true }));
  }
  function open(statement) {
    box.value = statement;
    note.hidden = true;
    run();
    document.getElementById("query").scrollIntoView({ block: "start" });
  }

  // Ready-made queries ------------------------------------------------------------------------------------------------
  function choose(query) {
    box.value = query.cypher;
    note.textContent = query.title + ". " + query.note + " On this page it " +
      (query.scope === "equals the full store" ? "equals the full store's answer."
        : query.scope === "part of the full store's rows" ? "gives part of the full store's rows." : "is true only on this subgraph.");
    note.hidden = false;
    run();
    document.getElementById("query").scrollIntoView({ block: "start" });
  }
  function drawReady(queries) {
    readyList.replaceChildren();
    queries.forEach(function (query) {
      var button = el("button", { type: "button", className: "link", text: query.title, "data-query": query.id });
      button.addEventListener("click", function () { choose(query); });
      readyList.appendChild(el("li", {}, [
        button, el("span", { className: "label", text: query.scope }),
        el("span", { className: "note", text: query.note }),
        el("span", { className: "source", text: "From " + query.source })
      ]));
    });
  }

  // Start -------------------------------------------------------------------------------------------------------------
  var began = performance.now();
  log("load_started", { engine: RELATE_WASM });
  Promise.all([import("./" + ENGINE)].concat(DATA.map(getJson))).then(function (loaded) {
    var engine = loaded[0], manifest = loaded[1], nodes = loaded[2], relationships = loaded[3], queries = loaded[4];
    var fetched = performance.now() - began;
    return engine.default().then(function () {
      db = new engine.RelateDb();
      var created = build(nodes, relationships);
      var held = { nodes: count("MATCH (n) RETURN count(n) AS n"), relationships: count("MATCH ()-[r]->() RETURN count(r) AS n") };
      if (held.nodes !== manifest.node_count || held.relationships !== manifest.relationship_count ||
          created.nodes !== held.nodes || created.relationships !== held.relationships) {
        throw new Error("the graph holds " + held.nodes + " nodes and " + held.relationships + " relationships; the " +
                        "subgraph files say " + manifest.node_count + " and " + manifest.relationship_count);
      }
      db.setStatementTimeout(STATEMENT_TIMEOUT_MS);
      var took = performance.now() - began;
      log("load_finished", { nodes: held.nodes, relationships: held.relationships, fetch_ms: Math.round(fetched), ms: Math.round(took) });
      drawReady(queries);
      runButton.addEventListener("click", run);
      box.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); run(); }
      });
      box.value = queries[0].cypher;
      ui.hidden = false;
      setStatus("Ready. relate-wasm " + RELATE_WASM + " holds " + fmt(held.nodes) + " nodes and " + fmt(held.relationships) +
                " relationships, loaded in " + ms(took) + ".", "ready");
      statusLine.setAttribute("data-load-ms", took.toFixed(0));
      window.dispatchEvent(new CustomEvent("crosstalk:ready", {
        detail: { read: read, open: open, log: log, el: el, fmt: fmt, ms: ms, rowCap: ROW_CAP }
      }));
    });
  }).catch(function (error) {
    var detail = String(error && error.message || error).slice(0, 200);
    fail("The page could not load Relate or the subgraph, so there is no query box. Reload to try again. (" + detail + ")",
         error, detail);
  });
})();
