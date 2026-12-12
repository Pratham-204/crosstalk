// "Trace a clip" on the query page. It waits for query.js to say the page is ready, then asks Relate three
// statements from explore.json through the read-only call it is handed. It never holds the database itself.
// Every string goes in through textContent. It logs counts and timings, never a uid, a statement or a row.
(function () {
  "use strict";
  var SAFE = /^[A-Za-z0-9_:.\-]+$/;    // a uid that may be written into a statement as a quoted literal
  var LABEL_CHARS = 20;                // longer labels are cut in the drawing and whole in the <title>
  var COLUMN_W = 170, NODE_W = 150, NODE_H = 24, ROW_H = 32, TOP = 34, PAD = 10;
  var COLUMNS = ["benchmark split", "benchmark clip", "shared source", "clips on that source", "their splits", "models"];
  var KINDS = { split: "split", clip: "clip", recording: "Freesound recording", video: "YouTube video", model: "model" };
  var EDGES = {
    IN_SPLIT: "clip to its split",
    CUT_FROM: "clip to the Freesound recording it is cut from",
    FROM_VIDEO: "clip to the YouTube video it comes from",
    TRAINED_ON: "model to a split, with the stored status"
  };

  var statusLine = document.getElementById("explore-status");
  var errorBox = document.getElementById("explore-error");
  var ui = document.getElementById("explore-ui");
  var pairList = document.getElementById("explore-pairs");
  var meta = document.getElementById("explore-meta");
  var clipTable = document.getElementById("explore-clips");
  var pathBox = document.getElementById("explore-path");
  var pathMeta = document.getElementById("explore-path-meta");
  var svg = document.getElementById("explore-graph");
  var legend = document.getElementById("explore-legend");
  var rowTable = document.getElementById("explore-rows");
  var openButton = document.getElementById("explore-open");

  var kit = null;          // what query.js hands over: read, open, log, el, fmt, ms, rowCap
  var statements = null;   // explore.json
  var state = { pair: null, uid: null };   // the whole of the explorer's state; everything is drawn from it

  function showError(step, lead, detail) {
    kit.log("explore_failed", { step: step, error: String(detail || lead).slice(0, 300) });
    errorBox.textContent = detail ? lead + "\n\n" + String(detail).slice(0, 300) : lead;
    errorBox.hidden = false;
  }
  // One read. Returns null when the step failed; the error is on the page by then.
  function ask(step, statement, params) {
    if (!kit.read) return null;
    errorBox.hidden = true;
    var started = performance.now(), envelope;
    try {
      envelope = kit.read(statement, params);
    } catch (error) {
      // The engine itself stopped. Drop the call so that nothing asks it again.
      kit.read = null;
      openButton.hidden = true;
      showError(step, "Relate stopped while answering, so the explorer makes no further call. Reload the page to start again.",
                error && error.message || error);
      return null;
    }
    if (envelope.error) {
      showError(step, "Relate could not answer this step. The query box below still works.", envelope.error);
      return null;
    }
    return { columns: envelope.columns || [], rows: envelope.rows || [], ms: performance.now() - started };
  }
  function plural(n, one, many) { return kit.fmt(n) + " " + (n === 1 ? one : many); }
  function samePair(a, b) { return !!a && !!b && a.benchmark === b.benchmark && a.training === b.training; }

  // Tables ------------------------------------------------------------------------------------------------------------
  function cell(value) {
    if (value === null || value === undefined) return kit.el("td", { className: "null", text: "null" });
    if (typeof value === "number") return kit.el("td", { className: "num", text: String(value) });
    return kit.el("td", { text: typeof value === "object" ? JSON.stringify(value) : String(value) });
  }
  // Fills a table with at most rowCap rows. `pick`, when given, turns one column's value into a button.
  function showRows(table, columns, rows, pickColumn, pick) {
    table.replaceChildren();
    if (!columns.length) return;
    table.appendChild(kit.el("thead", {}, [kit.el("tr", {}, columns.map(function (name) {
      return kit.el("th", { text: name, scope: "col" });
    }))]));
    var body = kit.el("tbody");
    rows.slice(0, kit.rowCap).forEach(function (row) {
      body.appendChild(kit.el("tr", {}, columns.map(function (name) {
        if (name !== pickColumn || row[name] === null) return cell(row[name]);
        var value = String(row[name]);
        var button = kit.el("button", { type: "button", className: "link", text: value, "data-uid": value,
                                        "aria-pressed": String(value === state.uid) });
        button.addEventListener("click", function () { pick(value); });
        return kit.el("td", {}, [button]);
      })));
    });
    table.appendChild(body);
  }
  function markChosen() {
    Array.prototype.forEach.call(pairList.querySelectorAll("button"), function (button) {
      var pair = { benchmark: button.getAttribute("data-benchmark"), training: button.getAttribute("data-training") };
      button.setAttribute("aria-pressed", String(samePair(pair, state.pair)));
    });
    Array.prototype.forEach.call(clipTable.querySelectorAll("button[data-uid]"), function (button) {
      button.setAttribute("aria-pressed", String(button.getAttribute("data-uid") === state.uid));
    });
    pathBox.hidden = state.uid === null;
  }

  // Pairs and clips ---------------------------------------------------------------------------------------------------
  function listPairs() {
    var answer = ask("pairs", statements.pairs, null);
    if (!answer) return;
    pairList.replaceChildren();
    answer.rows.forEach(function (row) {
      var pair = { benchmark: String(row.benchmark), training: String(row.training) };
      var button = kit.el("button", {
        type: "button", className: "pair", "aria-pressed": "false", "data-benchmark": pair.benchmark,
        "data-training": pair.training, "data-affected": String(row.affected),
        text: pair.benchmark + " and " + pair.training + ": " + plural(row.affected, "clip", "clips")
      });
      button.addEventListener("click", function () { choosePair(pair); });
      pairList.appendChild(button);
    });
    meta.textContent = "No pair chosen yet.";
    ui.hidden = false;
    statusLine.textContent = "Relate found " + plural(answer.rows.length, "pair", "pairs") + " of a benchmark and a training " +
      "split with a shared source in the proof subgraph on this page, in " + kit.ms(answer.ms) + ". Choose one.";
    statusLine.setAttribute("data-state", "ready");
    kit.log("explore_ready", { pairs: answer.rows.length, ms: Math.round(answer.ms) });
  }
  function choosePair(pair) {
    var answer = ask("clips", statements.clips, { benchmark: pair.benchmark, training: pair.training });
    if (!answer) return;
    state = { pair: pair, uid: null };
    var total = answer.rows.length, shown = Math.min(total, kit.rowCap);
    var kinds = {};
    answer.rows.forEach(function (row) { kinds[row.source_kind] = true; });
    var shares = kinds.recording && kinds.video ? "shares a source recording or shares a YouTube video with"
      : kinds.video ? "shares a YouTube video with" : "shares a source recording with";
    showRows(clipTable, answer.columns, answer.rows, "uid", chooseClip);
    meta.textContent = plural(total, "row", "rows") + ": each " + pair.benchmark + " clip listed " + shares +
      " at least one " + pair.training + " clip. " +
      "This is a contamination risk: exposure, not effect. Relate answered from the proof subgraph on this page in " +
      kit.ms(answer.ms) + "." + (total > shown ? " Showing the first " + shown + " of " + kit.fmt(total) + " rows." : "") +
      " Choose a clip to draw its path.";
    meta.setAttribute("data-rows", String(total));
    meta.setAttribute("data-ms", answer.ms.toFixed(1));
    markChosen();
    kit.log("explore_pair", { benchmark: pair.benchmark, training: pair.training, rows: total, shown: shown,
                              ms: Math.round(answer.ms) });
  }

  // The path ----------------------------------------------------------------------------------------------------------
  // Pure: the rows of the path statement in, PathGraph out. Nodes are unique by id, edges by from, type and to.
  function pathGraph(rows) {
    var graph = { nodes: [], edges: [] }, seenNodes = {}, seenEdges = {};
    function node(kind, key, column, label) {
      var id = kind + ":" + key;
      if (!seenNodes[id]) { seenNodes[id] = true; graph.nodes.push({ id: id, kind: kind, label: label, column: column }); }
      return id;
    }
    function edge(from, to, type, status) {
      var key = from + "|" + type + "|" + to;
      if (seenEdges[key]) return;
      seenEdges[key] = true;
      var made = { from: from, to: to, type: type };
      if (type === "TRAINED_ON") made.status = status;
      graph.edges.push(made);
    }
    (rows || []).forEach(function (row) {
      var clip = node("clip", row.eval_uid, 1, String(row.eval_uid));
      edge(clip, node("split", row.eval_split, 0, String(row.eval_split)), "IN_SPLIT");
      if (row.source_id === null || row.source_id === undefined) return;
      var kind = row.source_kind === "video" ? "video" : "recording";
      var cut = kind === "video" ? "FROM_VIDEO" : "CUT_FROM";
      var source = node(kind, row.source_id, 2, String(row.source_id));
      edge(clip, source, cut);
      if (row.train_uid === null || row.train_uid === undefined) return;
      var other = node("clip", row.train_uid, 3, String(row.train_uid));
      var split = node("split", row.train_split, 4, String(row.train_split));
      edge(other, source, cut);
      edge(other, split, "IN_SPLIT");
      if (row.model === null || row.model === undefined) return;
      edge(node("model", row.model, 5, String(row.model)), split, "TRAINED_ON", row.model_status);
    });
    return graph;
  }
  function shape(tag, attrs, children) {
    var made = document.createElementNS(svg.namespaceURI, tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (key === "text") made.textContent = attrs[key];
      else made.setAttribute(key, attrs[key]);
    });
    (children || []).forEach(function (child) { made.appendChild(child); });
    return made;
  }
  function cutLabel(label) { return label.length > LABEL_CHARS ? label.slice(0, LABEL_CHARS - 1) + "…" : label; }
  function drawGraph(graph) {
    var columns = COLUMNS.map(function () { return []; });
    graph.nodes.forEach(function (node) { columns[node.column].push(node); });
    var tallest = Math.max.apply(null, columns.map(function (column) { return column.length; }).concat([1]));
    var height = TOP + tallest * ROW_H + PAD, width = COLUMNS.length * COLUMN_W;
    var at = {};
    columns.forEach(function (column, index) {
      var offset = TOP + (tallest - column.length) * ROW_H / 2;
      column.forEach(function (node, row) { at[node.id] = { x: index * COLUMN_W + PAD, y: offset + row * ROW_H, node: node }; });
    });
    svg.replaceChildren();
    svg.setAttribute("viewBox", "0 0 " + width + " " + height);
    svg.setAttribute("width", String(width));
    svg.setAttribute("height", String(height));
    COLUMNS.forEach(function (title, index) {
      svg.appendChild(shape("text", { "class": "column", x: index * COLUMN_W + PAD, y: 16, text: title }));
    });
    graph.edges.forEach(function (edge) {
      var a = at[edge.from], b = at[edge.to];
      var left = a.x <= b.x ? a : b, right = a.x <= b.x ? b : a;
      var attrs = { "class": "edge", "data-type": edge.type, x1: left.x + NODE_W, y1: left.y + NODE_H / 2,
                    x2: right.x, y2: right.y + NODE_H / 2 };
      var said = a.node.label + " " + edge.type + " " + b.node.label;
      if (edge.type === "TRAINED_ON") {
        attrs["data-status"] = String(edge.status);
        said += " (status: " + String(edge.status) + ")";
      }
      svg.appendChild(shape("line", attrs, [shape("title", { text: said })]));
    });
    graph.nodes.forEach(function (node) {
      var spot = at[node.id];
      svg.appendChild(shape("g", { "class": "node", "data-kind": node.kind, "data-id": node.id,
                                   transform: "translate(" + spot.x + "," + spot.y + ")" }, [
        shape("title", { text: KINDS[node.kind] + " " + node.label }),
        shape("rect", { width: NODE_W, height: NODE_H, rx: node.kind === "model" ? 12 : 4 }),
        shape("text", { x: 8, y: 16, text: cutLabel(node.label) })
      ]));
    });
    svg.setAttribute("data-nodes", String(graph.nodes.length));
    svg.setAttribute("data-edges", String(graph.edges.length));
  }
  function drawLegend(graph) {
    var kinds = {}, types = {}, statuses = {};
    graph.nodes.forEach(function (node) { kinds[node.kind] = true; });
    graph.edges.forEach(function (edge) {
      types[edge.type] = true;
      if (edge.type === "TRAINED_ON") statuses[String(edge.status)] = true;
    });
    legend.replaceChildren();
    Object.keys(KINDS).forEach(function (kind) {
      if (kinds[kind]) legend.appendChild(kit.el("li", {}, [
        kit.el("span", { className: "swatch", "data-kind": kind, "aria-hidden": "true" }),
        kit.el("span", { text: "Box: " + KINDS[kind] })
      ]));
    });
    Object.keys(EDGES).forEach(function (type) {
      if (types[type]) legend.appendChild(kit.el("li", {}, [
        kit.el("span", { className: "stroke", "data-type": type, "aria-hidden": "true" }),
        kit.el("span", { text: "Line " + type + ": " + EDGES[type] +
          (type === "TRAINED_ON" ? " (here: " + Object.keys(statuses).sort().join(", ") + ")" : "") })
      ]));
    });
  }
  function chooseClip(uid) {
    var answer = ask("path", statements.path, { uid: uid });
    if (!answer) return;
    state = { pair: state.pair, uid: uid };
    var graph = pathGraph(answer.rows), total = answer.rows.length, shown = Math.min(total, kit.rowCap);
    drawGraph(graph);
    drawLegend(graph);
    showRows(rowTable, answer.columns, answer.rows, null, null);
    svg.setAttribute("aria-label", "Path of " + uid + " in the proof subgraph: " + plural(graph.nodes.length, "node", "nodes") +
      " and " + plural(graph.edges.length, "relationship", "relationships") + ", from its benchmark split through the source it " +
      "shares to the clips on that source, their splits and the models. The table below holds the same content.");
    pathMeta.textContent = "Path of " + uid + ": " + plural(total, "row", "rows") + " from Relate in " + kit.ms(answer.ms) +
      ", drawn as " + plural(graph.nodes.length, "node", "nodes") + " and " +
      plural(graph.edges.length, "relationship", "relationships") + ". Exposure, not effect." +
      (total > shown ? " The table shows the first " + shown + " of " + kit.fmt(total) + " rows." : "");
    pathMeta.setAttribute("data-rows", String(total));
    pathMeta.setAttribute("data-ms", answer.ms.toFixed(1));
    openButton.hidden = !SAFE.test(uid);
    markChosen();
    pathBox.scrollIntoView({ block: "nearest" });
    kit.log("explore_path", { rows: total, nodes: graph.nodes.length, edges: graph.edges.length, ms: Math.round(answer.ms) });
  }
  openButton.addEventListener("click", function () {
    // The query box passes no parameter, so the uid goes in as a quoted literal, and only when it is a plain one.
    if (!kit || !kit.read || state.uid === null || !SAFE.test(state.uid)) return;
    kit.open(statements.path.replace(/\$uid\b/g, "'" + state.uid + "'"));
  });

  window.addEventListener("crosstalk:ready", function (event) {
    var handed = event.detail;
    kit = { read: handed.read, open: handed.open, log: handed.log, el: handed.el, fmt: handed.fmt, ms: handed.ms,
            rowCap: handed.rowCap };
    statusLine.textContent = "Asking Relate which pairs share a source.";
    fetch("explore.json").then(function (response) {
      if (!response.ok) throw new Error("explore.json answered " + response.status);
      return response.json();
    }).then(function (loaded) {
      statements = loaded;
      listPairs();
    }).catch(function (error) {
      statusLine.textContent = "The explorer did not start.";
      statusLine.className = "status failed";
      statusLine.setAttribute("data-state", "failed");
      showError("load", "The explorer could not start. The query box below still works.", error && error.message || error);
    });
  });

  // query.js says the page will never be ready: Relate or the subgraph did not load, or the page came from disk.
  window.addEventListener("crosstalk:not-ready", function (event) {
    var handed = event.detail || {};
    var fromDisk = handed.state === "from-disk";
    statusLine.textContent = fromDisk
      ? "Not started: this copy was opened from a file on disk, so Relate cannot load here. The note at the top of " +
        "the page says where it runs."
      : "Not started: the page could not load Relate or the subgraph, so there is nothing to trace. Reload to try " +
        "again." + (handed.detail ? " (" + String(handed.detail).slice(0, 200) + ")" : "");
    statusLine.className = fromDisk ? "status" : "status failed";   // as query.js marks its own status line
    statusLine.setAttribute("data-state", fromDisk ? "from-disk" : "failed");
    if (handed.log) handed.log("explore_not_started", { reason: fromDisk ? "from_disk" : "load_failed" });
  });
})();
