// Draws the page from window.CROSSTALK (data.js, written by crosstalk/export_page.py). No network, no libraries.
// Every string goes in through textContent, never innerHTML.
(function () {
  "use strict";
  var data = window.CROSSTALK;
  if (!data) {
    document.getElementById("worked-paths").textContent = "data.js is missing. Run: python -m crosstalk.export_page";
    return;
  }

  var SOURCE_WORDS = { recording: "Freesound recording", video: "YouTube video" };
  var SHARES = { recording: "share that recording", video: "come from the same video" };
  var LEVEL_WORDS = { sound_id: "same recording", video: "same video", start: "same video and start",
                      window: "same video, starts under 10 s apart" };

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
  function pct(part, whole) { return whole ? (100 * part / whole).toFixed(1) + "%" : "n/a"; }
  function role(split) { return (data.splits[split] || {}).role || ""; }

  // Worked paths ---------------------------------------------------------------------------------------------------
  function workedPath(entry) {
    var rows = entry.paths, first = rows[0];
    var kind = first.source_kind;
    var box = el("article", { className: "path", "aria-label": "Path for " + entry.uid });
    var hops = el("div", { className: "hops" });
    hops.appendChild(el("div", { className: "hop" }, [
      el("h3", { text: "Benchmark clip" }),
      el("div", { className: "id", text: first.eval_uid }),
      el("div", { className: "muted", text: first.eval_split + " (" + role(first.eval_split) + ")" })
    ]));
    hops.appendChild(el("div", { className: "arrow", "aria-hidden": "true", text: "→" }));
    hops.appendChild(el("div", { className: "hop source" }, [
      el("h3", { text: "Cut from" }),
      el("div", { className: "id", text: kind ? SOURCE_WORDS[kind] + " " + first.source_id : "no source in the store" })
    ]));

    var groups = {}, order = [];
    rows.forEach(function (row) {
      if (!row.train_uid) return;
      if (!groups[row.train_split]) { groups[row.train_split] = { clips: [], models: [] }; order.push(row.train_split); }
      var g = groups[row.train_split];
      if (g.clips.indexOf(row.train_uid) < 0) g.clips.push(row.train_uid);
      if (row.model) {
        var m = row.model + " (" + row.model_status + ")";
        if (g.models.indexOf(m) < 0) g.models.push(m);
      }
    });
    hops.appendChild(el("div", { className: "arrow", "aria-hidden": "true", text: "→" }));
    var others = el("div", { className: "hop" }, [el("h3", { text: "Clips of other splits that " + (SHARES[kind] || "share it") })]);
    if (!order.length) others.appendChild(el("div", { className: "muted", text: "none" }));
    var list = el("ul");
    order.forEach(function (split) {
      var g = groups[split];
      var item = el("li", {}, [
        el("span", { className: "id", text: split }), el("span", { className: "tag", text: role(split) }),
        el("div", { className: "id muted", text: g.clips.slice(0, 3).join(", ") + (g.clips.length > 3 ? ", +" + (g.clips.length - 3) + " more" : "") })
      ]);
      if (g.models.length) item.appendChild(el("div", { text: "Papers that say they trained on it: " + g.models.join(", ") }));
      list.appendChild(item);
    });
    if (order.length) others.appendChild(list);
    hops.appendChild(others);
    box.appendChild(hops);
    box.appendChild(el("p", { className: "caption" }, [
      document.createTextNode("Reproduce: "), el("code", { text: "crosstalk explain " + entry.uid })
    ]));
    return box;
  }
  var paths = document.getElementById("worked-paths");
  data.worked.forEach(function (entry) { paths.appendChild(workedPath(entry)); });
  if (!data.worked.length) paths.appendChild(el("p", { className: "muted", text: "No worked path in this store." }));

  // Matrix --------------------------------------------------------------------------------------------------------
  var state = { family: "freesound", level: "video" };
  function splitsWhere(family, flag) {
    return Object.keys(data.splits).filter(function (name) {
      var s = data.splits[name];
      return s.family === family && s[flag];
    });
  }
  function drawMatrix() {
    var table = document.getElementById("matrix-table");
    table.textContent = "";
    var level = state.family === "freesound" ? "sound_id" : state.level;
    var cells = data.matrix[state.family].filter(function (c) { return c.level === level; });
    var byKey = {};
    cells.forEach(function (c) { byKey[c.train_split + "|" + c.eval_split] = c; });
    var rows = splitsWhere(state.family, "matrix_row"), cols = splitsWhere(state.family, "matrix_col");
    table.appendChild(el("caption", { text: (state.family === "freesound" ? "Freesound splits, " : "YouTube splits, ") + LEVEL_WORDS[level] }));
    var head = el("tr", {}, [el("th", { scope: "col", text: "training split ↓ / benchmark →" })]);
    cols.forEach(function (c) { head.appendChild(el("th", { scope: "col", text: c })); });
    table.appendChild(el("thead", {}, [head]));
    var body = el("tbody");
    rows.forEach(function (r) {
      var tr = el("tr", {}, [el("th", { scope: "row", text: r })]);
      cols.forEach(function (c) {
        if (r === c) { tr.appendChild(el("td", { className: "zero", text: "—" })); return; }
        var cell = byKey[r + "|" + c];
        var size = cell ? cell.eval_split_size : data.splits[c].size;
        if (!cell) { tr.appendChild(el("td", { className: "zero", title: "0 of " + fmt(size), text: "0" })); return; }
        var share = size ? cell.eval_items_affected / size : 0;
        var title = fmt(cell.shared_sources) + " shared " + (state.family === "freesound" ? "recordings" : "videos") +
          ". " + cell.relation + "." + (cell.inherited ? " Inherited: " + cell.inherited : "") +
          (cell.inferred ? " Inferred: " + cell.inferred : "");
        var td = el("td", { title: title }, [
          el("span", { className: "pct", text: pct(cell.eval_items_affected, size) }),
          el("span", { className: "frac", text: fmt(cell.eval_items_affected) + " / " + fmt(size) }),
          el("span", { className: "rel", text: cell.relation }),
          cell.inherited ? el("span", { className: "mark", text: "inherited" }) : null,
          cell.inferred ? el("span", { className: "mark", text: "inferred" }) : null
        ]);
        td.style.background = "rgba(var(--heat), " + (0.08 + 0.6 * Math.sqrt(share)).toFixed(3) + ")";
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    document.getElementById("matrix-empty").hidden = cells.length > 0;
  }
  var switchButtons = document.querySelectorAll("#family-switch button");
  Array.prototype.forEach.call(switchButtons, function (button) {
    button.addEventListener("click", function () {
      state.family = button.getAttribute("data-family");
      Array.prototype.forEach.call(switchButtons, function (b) { b.setAttribute("aria-selected", String(b === button)); });
      document.getElementById("level-control").hidden = state.family !== "youtube";
      document.querySelector('[data-figure="matrix_freesound"]').hidden = state.family !== "freesound";
      document.querySelector('[data-figure="matrix_youtube"]').hidden = state.family !== "youtube";
      drawMatrix();
    });
  });
  document.getElementById("level-select").addEventListener("change", function (event) {
    state.level = event.target.value;
    drawMatrix();
  });
  drawMatrix();

  // Benchmark pairs and folds ---------------------------------------------------------------------------------------
  function listTable(id, caption, headers, rows) {
    var table = document.getElementById(id);
    table.appendChild(el("caption", { text: caption }));
    table.appendChild(el("thead", {}, [el("tr", {}, headers.map(function (h) {
      return el("th", { scope: "col", className: h.num ? "num" : "", text: h.label });
    }))]));
    var body = el("tbody");
    if (!rows.length) body.appendChild(el("tr", {}, [el("td", { colspan: String(headers.length), className: "muted", text: "none" })]));
    rows.forEach(function (cells) {
      body.appendChild(el("tr", {}, cells.map(function (value, i) {
        return el("td", { className: headers[i].num ? "num" : "", text: String(value) });
      })));
    });
    table.appendChild(body);
  }
  var pairRows = data.benchmark_pairs.filter(function (p) { return p.level === "sound_id" || p.level === "video"; })
    .concat(data.folds)
    .map(function (p) {
      return [p.eval_split, p.train_split, p.relation, LEVEL_WORDS[p.level] || p.level,
              fmt(p.eval_items_affected) + " of " + fmt(p.eval_split_size), pct(p.eval_items_affected, p.eval_split_size)];
    });
  listTable("benchmark-table", "Benchmark clips that share a source with another benchmark",
            [{ label: "benchmark" }, { label: "shares a source with" }, { label: "relation" }, { label: "match" },
             { label: "clips", num: true }, { label: "share", num: true }], pairRows);

  // Coverage -------------------------------------------------------------------------------------------------------
  var listRows = data.coverage.wavcaps.map(function (r) {
    return [r.eval_split, r.train_split, r.list_name === "wavcaps_any" ? "any of the three" : r.list_name,
            fmt(r.eval_items_affected), fmt(r.covered), fmt(r.eval_items_affected - r.covered)];
  });
  listTable("coverage-table", "WavCaps's lists against the clips that overlap WavCaps",
            [{ label: "benchmark" }, { label: "WavCaps part" }, { label: "list" }, { label: "affected", num: true },
             { label: "on the list", num: true }, { label: "not on it", num: true }], listRows);
  listTable("dcase-table", "DCASE 2024's forbidden Freesound IDs",
            [{ label: "split" }, { label: "list" }, { label: "clips on the list", num: true },
             { label: "recordings", num: true }],
            data.coverage.dcase.map(function (r) { return [r.eval_split, r.list_name, fmt(r.eval_items), fmt(r.sources)]; }));

  // Provenance: every figure names its query file and a command that reruns it ----------------------------------
  Array.prototype.forEach.call(document.querySelectorAll("[data-figure]"), function (node) {
    var figure = (data.figures || {})[node.getAttribute("data-figure")];
    if (!figure) { node.hidden = true; return; }
    node.appendChild(document.createTextNode("Query: "));
    node.appendChild(el("code", { text: figure.query_file }));
    node.appendChild(document.createTextNode(". Rerun: "));
    node.appendChild(el("code", { text: figure.command }));
  });

  // Footer and banner ----------------------------------------------------------------------------------------------
  document.getElementById("fixture-banner").hidden = !data.store.fixture;
  document.getElementById("store-meta").textContent = "Data: " + data.store.file + " (" + fmt(data.store.nodes) +
    " nodes, " + fmt(data.store.relationships) + " relationships, SHA-256 " + data.store.sha256.slice(0, 12) +
    "…). Exported from Relate " + data.relate_version + " at commit " + (data.commit ? data.commit.slice(0, 12) : "unknown") +
    " with python -m crosstalk.export_page.";
})();
