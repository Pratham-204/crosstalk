(function () {
  "use strict";
  var SAFE = /^[A-Za-z0-9_:.\-]+$/;    // a uid that may be written into a statement as a quoted literal
  var LABEL_CHARS = 20;                // longer labels are cut in the drawing and whole in the <title>
  var COLUMN_W = 170, NODE_W = 150, NODE_H = 24, ROW_H = 32, TOP = 34, PAD = 10;
  var COLUMNS = ["benchmark split", "benchmark clip", "shared source", "clips on that source", "their splits", "models"];
  var SPLIT_LABELS = {
    audiocaps_test: "AudioCaps test",
    audioset_balanced: "AudioSet balanced",
    audioset_eval: "AudioSet eval",
    audioset_unbalanced: "AudioSet unbalanced",
    esc50: "ESC-50",
    us8k: "UrbanSound8K",
    fsd50k_train: "FSD50K train",
    wavcaps_fs: "WavCaps Freesound"
  };
  var KINDS = { split: "split", clip: "clip", recording: "Freesound recording", video: "YouTube video", model: "model" };
  var EDGES = {
    IN_SPLIT: "Clip belongs to split",
    CUT_FROM: "Clip comes from Freesound recording",
    FROM_VIDEO: "Clip comes from YouTube video",
    TRAINED_ON: "Reported training data"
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

  var kit = null;
  var statements = null;
  var state = { pair: null, uid: null };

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
  function samePair(a, b) { return !!a && !!b && a.benchmark === b.benchmark && a.training === b.training; }
  function splitLabel(key) { return SPLIT_LABELS[key] || String(key).replace(/_/g, " "); }

  function cell(value) {
    if (value === null || value === undefined) return kit.el("td", { className: "null", text: "null" });
    if (typeof value === "number") return kit.el("td", { className: "num", text: String(value) });
    return kit.el("td", { text: typeof value === "object" ? JSON.stringify(value) : String(value) });
  }
  function clipRow(row) {
    var label = row.label ? String(row.label).replace(/_/g, " ") : "";
    var button = kit.el("button", { type: "button", className: "link", "data-uid": row.uid,
                                    "aria-pressed": "false" }, [
      label ? kit.el("span", { text: label }) : null, kit.el("code", { text: row.uid })
    ]);
    button.addEventListener("click", function () { chooseClip(row.uid); });
    return kit.el("tr", {}, [
      kit.el("td", {}, [button]),
      kit.el("td", {}, [kit.el("span", { text: row.source_kind === "video" ? "YouTube" : "Freesound" }),
                         kit.el("code", { text: row.source_id })]),
      cell(row.training_clips)
    ]);
  }

  function showRows(table, columns, rows, render) {
    table.replaceChildren();
    if (!columns.length) return;
    table.appendChild(kit.el("thead", {}, [kit.el("tr", {}, columns.map(function (name) {
      return kit.el("th", { text: name, scope: "col" });
    }))]));
    var body = kit.el("tbody");
    rows.slice(0, kit.rowCap).forEach(function (row) { body.appendChild(render(row)); });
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

  function listPairs() {
    var answer = ask("pairs", statements.pairs, null);
    if (!answer) return;
    var pairs = answer.rows.slice().sort(function (a, b) {
      return Number(b.training === "fsd50k_train") - Number(a.training === "fsd50k_train") ||
             splitLabel(a.benchmark).localeCompare(splitLabel(b.benchmark));
    });
    pairList.replaceChildren();
    pairs.forEach(function (row) {
      var pair = { benchmark: String(row.benchmark), training: String(row.training) };
      var benchmark = splitLabel(pair.benchmark), training = splitLabel(pair.training);
      var count = kit.fmt(row.affected);
      var button = kit.el("button", {
        type: "button", className: "pair", "aria-pressed": "false", "data-benchmark": pair.benchmark,
        "data-training": pair.training, "data-affected": String(row.affected),
        "aria-label": benchmark + " and " + training + ", " + count + (row.affected === 1 ? " affected clip" : " affected clips")
      }, [
        kit.el("span", { className: "pair-benchmark", text: benchmark }),
        kit.el("span", { className: "pair-training", text: training }),
        kit.el("span", { className: "pair-count", text: count })
      ]);
      button.addEventListener("click", function () { choosePair(pair); });
      pairList.appendChild(button);
    });
    meta.hidden = true;
    ui.hidden = false;
    statusLine.textContent = "";
    statusLine.hidden = true;
    statusLine.setAttribute("data-state", "ready");
    kit.log("explore_ready", { pairs: answer.rows.length, ms: Math.round(answer.ms) });
  }
  function choosePair(pair) {
    var answer = ask("clips", statements.clips, { benchmark: pair.benchmark, training: pair.training });
    if (!answer) return;
    var changed = !samePair(state.pair, pair);
    state = { pair: pair, uid: null };
    var total = answer.rows.length, shown = Math.min(total, kit.rowCap);
    showRows(clipTable, ["Test clip", "Source", "Training clips"], answer.rows, clipRow);
    var capNote = total > shown ? "Showing " + kit.fmt(shown) + " of " + kit.fmt(total) + " clips. " : "";
    meta.hidden = false;
    meta.textContent = total ? capNote + "Choose a clip to trace its source." : "No matching clips.";
    meta.setAttribute("data-rows", String(total));
    meta.setAttribute("data-ms", answer.ms.toFixed(1));
    markChosen();
    meta.focus({ preventScroll: true });
    if (changed) {
      clipTable.parentElement.scrollTop = 0;
      var firstClip = clipTable.querySelector("button[data-uid]");
      var results = (firstClip || meta).getBoundingClientRect();
      if (results.top < 0 || results.bottom > window.innerHeight) meta.scrollIntoView({ block: "start" });
    }
    kit.log("explore_pair", { benchmark: pair.benchmark, training: pair.training, rows: total, shown: shown,
                              ms: Math.round(answer.ms) });
  }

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
      edge(clip, node("split", row.eval_split, 0, splitLabel(row.eval_split)), "IN_SPLIT");
      if (row.source_id === null || row.source_id === undefined) return;
      var kind = row.source_kind === "video" ? "video" : "recording";
      var cut = kind === "video" ? "FROM_VIDEO" : "CUT_FROM";
      var source = node(kind, row.source_id, 2, String(row.source_id));
      edge(clip, source, cut);
      if (row.train_uid === null || row.train_uid === undefined) return;
      var other = node("clip", row.train_uid, 3, String(row.train_uid));
      var split = node("split", row.train_split, 4, splitLabel(row.train_split));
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
      var said = EDGES[edge.type] + ". " + a.node.label + " to " + b.node.label;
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
        kit.el("span", { text: KINDS[kind] })
      ]));
    });
    Object.keys(EDGES).forEach(function (type) {
      if (types[type]) legend.appendChild(kit.el("li", {}, [
        kit.el("span", { className: "stroke", "data-type": type, "aria-hidden": "true" }),
        kit.el("span", { text: EDGES[type] +
          (type === "TRAINED_ON" ? " (" + Object.keys(statuses).sort().join(", ") + ")" : "") })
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
    showRows(rowTable, answer.columns, answer.rows, function (row) {
      return kit.el("tr", {}, answer.columns.map(function (name) { return cell(row[name]); }));
    });
    svg.setAttribute("aria-label", "Path for " + uid + ". Its shared source links clips, their splits, and any models.");
    var first = answer.rows[0];
    var splits = graph.nodes.filter(function (node) { return node.kind === "split"; })
      .map(function (node) { return node.label; });
    pathMeta.textContent = first && first.source_id != null
      ? KINDS[first.source_kind] + " " + first.source_id + " appears in " + new Intl.ListFormat("en").format(splits) + "."
      : "Path for " + uid + ".";
    if (total > shown) pathMeta.textContent += " The path table shows " + kit.fmt(shown) + " of " + kit.fmt(total) + " rows.";
    pathMeta.setAttribute("data-rows", String(total));
    pathMeta.setAttribute("data-ms", answer.ms.toFixed(1));
    openButton.hidden = !SAFE.test(uid);
    markChosen();
    pathBox.querySelector("details").open = false;
    pathBox.querySelector(".graph-scroll").scrollLeft = 0;
    pathBox.scrollIntoView({ block: "nearest" });
    pathMeta.focus({ preventScroll: true });
    kit.log("explore_path", { rows: total, nodes: graph.nodes.length, edges: graph.edges.length, ms: Math.round(answer.ms) });
  }
  openButton.addEventListener("click", function () {
    // The query box passes no parameter, so the uid goes in as a quoted literal, and only when it is a plain one.
    if (!kit || !kit.read || state.uid === null || !SAFE.test(state.uid)) return;
    kit.open(statements.path.replace(/\$uid\b/g, "'" + state.uid + "'"));
  });

  window.addEventListener("crosstalk:ready", function (event) {
    var handed = event.detail;
    kit = { read: handed.read, open: handed.open, log: handed.log, el: handed.el, fmt: handed.fmt,
            rowCap: handed.rowCap };
    statusLine.textContent = "Loading pairs.";
    statusLine.hidden = false;
    fetch("explore.json").then(function (response) {
      if (!response.ok) throw new Error("explore.json answered " + response.status);
      return response.json();
    }).then(function (loaded) {
      statements = loaded;
      listPairs();
    }).catch(function (error) {
      statusLine.textContent = "The explorer did not start.";
      statusLine.hidden = false;
      statusLine.className = "status failed";
      statusLine.setAttribute("data-state", "failed");
      showError("load", "The explorer could not start. The query box below still works.", error && error.message || error);
    });
  });

  window.addEventListener("crosstalk:not-ready", function (event) {
    var handed = event.detail || {};
    var fromDisk = handed.state === "from-disk";
    statusLine.hidden = false;
    statusLine.textContent = fromDisk
      ? "Not started: this copy was opened from a file on disk, so Relate cannot load here. The note at the top of " +
        "the page says where it runs."
      : "Not started: the page could not load Relate or the subgraph, so there is nothing to trace. Reload to try " +
        "again." + (handed.detail ? " (" + String(handed.detail).slice(0, 200) + ")" : "");
    statusLine.className = fromDisk ? "status" : "status failed";
    statusLine.setAttribute("data-state", fromDisk ? "from-disk" : "failed");
    if (handed.log) handed.log("explore_not_started", { reason: fromDisk ? "from_disk" : "load_failed" });
  });
})();
