// Draws the page from window.CROSSTALK (data.js, written by crosstalk/export_page.py). No network, no libraries.
// Every string goes in through textContent, never innerHTML.
(function () {
  "use strict";
  var data = window.CROSSTALK;
  if (!data) {
    document.getElementById("highlights").textContent = "The counts could not load. Reload this page to try again.";
    console.error(JSON.stringify({ stage: "findings", event: "data_missing" }));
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

  var benchmarks = { esc50: "ESC-50", us8k: "UrbanSound8K", clotho_eval: "Clotho" };
  var splitNames = {
    audiocaps_test: "AudioCaps test", audiocaps_train: "AudioCaps train", audiocaps_val: "AudioCaps validation",
    audioset_eval: "AudioSet evaluation", audioset_balanced: "AudioSet balanced", audioset_unbalanced: "AudioSet unbalanced",
    clotho_dev: "Clotho development", clotho_val: "Clotho validation", clotho_eval: "Clotho evaluation",
    esc50: "ESC-50", us8k: "UrbanSound8K", fsd50k_eval: "FSD50K evaluation",
    fsd50k_train: "FSD50K train", fsd50k_val: "FSD50K validation", vggsound_test: "VGGSound test",
    vggsound_train: "VGGSound train", wavcaps_as: "WavCaps AudioSet", wavcaps_fs: "WavCaps Freesound"
  };
  function splitName(key) { return splitNames[key] || key; }
  var highlights = document.getElementById("highlights");
  data.matrix.freesound.filter(function (row) {
    return row.train_split === "fsd50k_train" && row.level === "sound_id" && benchmarks[row.eval_split];
  }).sort(function (a, b) {
    return b.eval_items_affected / b.eval_split_size - a.eval_items_affected / a.eval_split_size;
  }).forEach(function (row) {
    var count = row.eval_items_affected, total = row.eval_split_size;
    var share = (100 * count / total).toFixed(2) + "%";
    var fill = el("span");
    fill.style.width = share;
    highlights.appendChild(el("li", {}, [
      el("strong", { text: benchmarks[row.eval_split] }),
      el("span", { className: "fraction", text: fmt(count) + " of " + fmt(total) }),
      el("span", { className: "share", text: share }),
      el("div", { className: "scale", "aria-hidden": "true" }, [fill])
    ]));
  });
  if (!highlights.children.length) highlights.closest("figure").hidden = true;
  console.info(JSON.stringify({ stage: "findings", event: "summary_ready", commit: data.commit, rows: highlights.children.length }));

  function revealTopic() {
    var section = document.getElementById(location.hash.slice(1));
    var topic = section && section.querySelector(":scope > details.topic");
    if (topic) {
      topic.open = true;
      section.scrollIntoView({block: "start"});
    }
  }
  window.addEventListener("hashchange", revealTopic);
  document.querySelector('a[href="#published"]').addEventListener("click", function () {
    document.querySelector("#published > details").open = true;
  });
  revealTopic();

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

    var groups = {}, order = [], trainedBy = {};
    rows.forEach(function (row) {
      if (!row.train_uid) return;
      if (!groups[row.train_split]) { groups[row.train_split] = { clips: [], models: [] }; order.push(row.train_split); }
      var g = groups[row.train_split];
      if (g.clips.indexOf(row.train_uid) < 0) g.clips.push(row.train_uid);
      if (row.model) {
        if (!trainedBy[row.model]) trainedBy[row.model] = [];
        if (trainedBy[row.model].indexOf(row.train_split) < 0) trainedBy[row.model].push(row.train_split);
        var m = row.model + " (" + row.model_status + " claim)";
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
    var onPath = entry.models || [];
    if (onPath.length) {
      var reported = el("ul", { className: "models-on-path" });
      onPath.forEach(function (m) {
        if (!m.reports) {
          reported.appendChild(el("li", { className: "muted", text: m.model + " does not report a number on " + m.benchmark + "." }));
          return;
        }
        var item = el("li", {}, [
          document.createTextNode(m.model + " reports " + m.benchmark + ": " + span(m.low, m.high, m.benchmark_size) + ". "),
          partialMark(modelByName(m.model)), document.createTextNode(" "), modelLink(m.model, "Model view")
        ]);
        item.appendChild(el("details", {}, [
          el("summary", { text: "Evidence from the paper" }),
          modelFields(modelByName(m.model), m.benchmark, trainedBy[m.model] || [])
        ]));
        reported.appendChild(item);
      });
      box.appendChild(el("details", {}, [el("summary", { text: "Model results and citations" }), reported]));
    }
    box.appendChild(el("p", { className: "caption" }, [
      document.createTextNode("Reproduce: "), el("code", { text: "crosstalk explain " + entry.uid })
    ]));
    return box;
  }
  // Beside a worked path's count: what the paper reports and its caveat, what it says it trained on (with the
  // exposure type) for the splits on this path, and its own statement on overlap.
  // A paper can report several numbers on one benchmark; the setting, when the data has it, tells them apart.
  function reportedText(x) { return x.metric + " " + x.value + (x.setting ? " on " + x.setting : ""); }
  function modelFields(m, benchmark, splits) {
    var fields = el("dl", { className: "model-fields" });
    if (!m) return fields;
    var b = m.benchmarks.filter(function (x) { return x.benchmark === benchmark; })[0];
    (b ? b.metrics : []).forEach(function (x) {
      fields.appendChild(el("dt", { text: "Reported" }));
      fields.appendChild(el("dd", { text: reportedText(x) + (x.caveat ? ". The paper's own label: “" + x.caveat + "”" : "") }));
    });
    var seen = {};
    m.edges.forEach(function (e) {
      if (splits.indexOf(e.train_split) < 0 || seen[e.edge_id]) return;
      seen[e.edge_id] = true;
      fields.appendChild(el("dt", { text: "Trained on " + e.train_split + " (" + e.exposure_type + ")" }));
      fields.appendChild(el("dd", {}, [quoteBlock(e.quote, e.url)]));
    });
    fields.appendChild(el("dt", { text: "On overlap, the paper says" }));
    fields.appendChild(el("dd", {}, [quoteBlock(m.overlap_statement, m.overlap_url)]));
    return fields;
  }
  // Models -----------------------------------------------------------------------------------------------------------
  var models = data.models || [];
  var notes = data.notes || {};
  // A model's range by its two named ends (design s10 item 4). The data keys stay low and high.
  var CONFIRMED = notes.confirmed_end || "confirmed whole splits", STATED = notes.stated_end || "all stated splits";
  function span(low, high, size) {
    if (low === high) return fmt(low) + " of " + fmt(size) + " clips (" + pct(low, size) + ") through " + CONFIRMED + " and " + STATED + " alike";
    return fmt(low) + " of " + fmt(size) + " clips (" + pct(low, size) + ") through " + CONFIRMED + ", " +
           fmt(high) + " (" + pct(high, size) + ") through " + STATED;
  }
  function modelByName(name) { return models.filter(function (x) { return x.name === name; })[0]; }
  function partialMark(m) {
    return m && m.partial ? el("span", { className: "tag partial", title: notes.partial || "", text: "partial" }) : null;
  }
  function modelLink(name, text) {
    var button = el("button", { type: "button", className: "link", text: text || name });
    button.addEventListener("click", function () {
      showModel(name);
      var modelsSection = document.getElementById("models");
      modelsSection.querySelector("details").open = true;
      modelsSection.scrollIntoView();
      document.getElementById("model-select").focus({ preventScroll: true });
    });
    return button;
  }
  function quoteBlock(text, url) {
    var q = el("blockquote", { text: text });
    if (!url) return q;
    return el("div", {}, [q, el("a", { href: url, text: "source" })]);
  }
  function rangeCell(b) {
    var size = b.benchmark_size || 1;
    var bar = el("div", { className: "bar", "aria-hidden": "true" }, [el("div", { className: "bar-stated" }), el("div", { className: "bar-confirmed" })]);
    bar.childNodes[0].style.width = (100 * b.high / size).toFixed(2) + "%";
    bar.childNodes[1].style.width = (100 * b.low / size).toFixed(2) + "%";
    return el("td", { className: "range" }, [el("div", { text: span(b.low, b.high, b.benchmark_size) }), bar]);
  }
  function drawModelTable() {
    var table = document.getElementById("models-table");
    table.appendChild(el("caption", { text: "Benchmark clips that share a source with the training data each paper names" }));
    table.appendChild(el("thead", {}, [el("tr", {}, ["model", "benchmark", "clips through " + CONFIRMED + ", then " + STATED, "removed overlaps"].map(function (h) {
      return el("th", { scope: "col", text: h });
    }))]));
    var body = el("tbody");
    if (!models.length) body.appendChild(el("tr", {}, [el("td", { colspan: "4", className: "muted", text: "No model in this store reports a benchmark." })]));
    models.forEach(function (m) {
      m.benchmarks.forEach(function (b, i) {
        body.appendChild(el("tr", {}, [
          el("td", {}, i === 0 ? [modelLink(m.name), partialMark(m)] : []),
          el("td", { text: b.benchmark }),
          rangeCell(b),
          el("td", { text: b.cleaned ? "yes, says the paper" : "no statement" })
        ]));
      });
    });
    table.appendChild(body);
  }
  function edgeTable(m, b) {
    var edges = {};
    m.edges.forEach(function (e) { edges[e.edge_id + "|" + e.train_split] = e; });
    var table = el("table", { className: "list edges" });
    table.appendChild(el("thead", {}, [el("tr", {}, [
      el("th", { scope: "col", className: "num", text: "line" }), el("th", { scope: "col", text: "training split" }),
      el("th", { scope: "col", className: "num", text: "clips" }), el("th", { scope: "col", text: "status, coverage, type" }),
      el("th", { scope: "col", text: "counted in" }), el("th", { scope: "col", text: "the paper's words" })
    ])]));
    var body = el("tbody"), seen = {};
    b.per_edge.forEach(function (row) {
      var e = edges[row.edge_id + "|" + row.train_split];
      var what = el("td", { text: e.status + ", " + e.coverage + ", " + e.exposure_type });
      if (e.successor) what.appendChild(el("span", { className: "label", text: notes.successor_label }));
      var words = el("details", {}, [el("summary", { text: "quote" }), quoteBlock(e.quote, e.url)]);
      body.appendChild(el("tr", {}, [
        el("td", { className: "num", text: String(row.edge_id) }), el("td", { text: row.train_split }),
        el("td", { className: "num", text: fmt(row.affected) }), what,
        el("td", { text: e.counts_in_low ? "both ends" : STATED + " only" }), el("td", {}, [words])
      ]));
      if (!row.affected) return;   // a note qualifies a count; a zero needs none
      [e.note, e.successor ? notes.successor : null].forEach(function (note) {
        if (!note) return;
        if (!seen[note]) seen[note] = [];
        if (seen[note].indexOf(row.train_split) < 0) seen[note].push(row.train_split);
      });
    });
    table.appendChild(body);
    var noteList = el("ul", { className: "muted" });
    Object.keys(seen).forEach(function (note) { noteList.appendChild(el("li", { text: seen[note].join(", ") + ": " + note })); });
    return el("div", {}, [el("div", { className: "table-scroll" }, [table]), Object.keys(seen).length ? noteList : null]);
  }
  function showModel(name) {
    var select = document.getElementById("model-select");
    var detail = document.getElementById("model-detail");
    var m = modelByName(name);
    detail.textContent = "";
    if (!m) { detail.hidden = true; return; }
    detail.hidden = false;
    select.value = name;
    detail.appendChild(el("h3", {}, [document.createTextNode(m.name + " "), partialMark(m)]));
    if (m.partial) detail.appendChild(el("p", { className: "muted", text: notes.partial }));
    detail.appendChild(el("details", {}, [
      el("summary", { text: "What the paper says about overlap" }),
      quoteBlock(m.overlap_statement, m.overlap_url)
    ]));
    if (m.not_in_graph.length) {
      var missing = el("ul");
      m.not_in_graph.forEach(function (row) { missing.appendChild(el("li", { text: "Not counted (" + row.table_split + "): " + row.note })); });
      detail.appendChild(el("details", {}, [
        el("summary", { text: "These counts exclude training data outside the graph" }), missing
      ]));
    }
    m.benchmarks.forEach(function (b) {
      var name = splitName(b.benchmark);
      var panel = el("details", { className: "model-result" }, [
        el("summary", { text: name + (b.cleaned ? " · Paper reports removing overlaps" : "") }),
        el("p", { text: span(b.low, b.high, b.benchmark_size) })
      ]);
      var reported = el("ul");
      b.metrics.forEach(function (x) {
        var item = el("li", { text: "Reported " + reportedText(x) });
        if (x.caveat) item.appendChild(el("span", { className: "muted", text: ". The paper's own label: \u201c" + x.caveat + "\u201d" }));
        reported.appendChild(item);
      });
      panel.appendChild(reported);
      panel.appendChild(edgeTable(m, b));
      detail.appendChild(panel);
    });
  }
  function drawModels() {
    drawModelTable();
    var select = document.getElementById("model-select");
    models.forEach(function (m) { select.appendChild(el("option", { value: m.name, text: m.partial ? m.name + " (partial)" : m.name })); });
    select.addEventListener("change", function () { showModel(select.value); });
    if (models.length) showModel(models[0].name);
    else document.getElementById("model-detail").hidden = true;
    var strip = document.getElementById("strip-list");
    (data.strip || []).forEach(function (row) {
      var what = row.edge === "APPLIED" ? " applied the exclusion list " : " removed overlaps with ";
      strip.appendChild(el("li", {}, [
        document.createTextNode(row.model + what), el("code", { text: row.target }), document.createTextNode(". "),
        el("details", {}, [el("summary", { text: "the paper's words" }), quoteBlock(row.quote, row.url)])
      ]));
    });
    if (!(data.strip || []).length) strip.appendChild(el("li", { className: "muted", text: "none in this store" }));
  }

  var paths = document.getElementById("worked-paths");
  data.worked.forEach(function (entry) { paths.appendChild(workedPath(entry)); });
  if (!data.worked.length) paths.appendChild(el("p", { className: "muted", text: "No worked path in this store." }));
  drawModels();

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
    cols.forEach(function (c) { head.appendChild(el("th", { scope: "col", text: splitName(c), title: c })); });
    table.appendChild(el("thead", {}, [head]));
    var body = el("tbody");
    rows.forEach(function (r) {
      var tr = el("tr", {}, [el("th", { scope: "row", text: splitName(r), title: r })]);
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
        if ((data.cell_clips || {})[r + "|" + c]) {
          td.className = "has-clips";
          td.setAttribute("tabindex", "0");
          td.setAttribute("role", "button");
          td.addEventListener("click", function () { showClips(td, r, c, level); });
          td.addEventListener("keydown", function (event) {
            if (event.key === "Enter" || event.key === " ") { event.preventDefault(); showClips(td, r, c, level); }
          });
        }
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    document.getElementById("matrix-empty").hidden = cells.length > 0;
  }
  function showClips(td, train, benchmark, level) {
    var box = document.getElementById("cell-clips");
    var entry = data.cell_clips[train + "|" + benchmark];
    Array.prototype.forEach.call(document.querySelectorAll("#matrix-table td.selected"), function (n) { n.classList.remove("selected"); });
    td.classList.add("selected");
    box.textContent = "";
    box.hidden = false;
    box.appendChild(el("h3", { text: benchmark + " clips that share a source with " + train }));
    if (entry.withheld) {
      box.appendChild(el("p", { text: entry.withheld }));
    } else {
      var shown = entry.clips.length < entry.total ? "The first " + entry.clips.length + " of " + fmt(entry.total) + ", by uid" : "All " + fmt(entry.total);
      if (level === "start" || level === "window") shown += ", matched on the same video (the list does not narrow by start)";
      box.appendChild(el("p", { className: "muted", text: shown + "." }));
      var list = el("ul");
      entry.clips.forEach(function (uid) { list.appendChild(el("li", { text: uid })); });
      box.appendChild(list);
    }
    box.appendChild(el("p", { className: "muted" }, [document.createTextNode("Every clip: "),
      el("code", { text: "crosstalk audit --eval " + benchmark + " --train " + train + " --out manifest.csv" })]));
  }
  var switchButtons = document.querySelectorAll("#family-switch button");
  Array.prototype.forEach.call(switchButtons, function (button) {
    button.addEventListener("click", function () {
      state.family = button.getAttribute("data-family");
      Array.prototype.forEach.call(switchButtons, function (b) { b.setAttribute("aria-selected", String(b === button)); });
      document.getElementById("level-control").hidden = state.family !== "youtube";
      document.querySelector('[data-figure="matrix_freesound"]').hidden = state.family !== "freesound";
      document.querySelector('[data-figure="matrix_youtube"]').hidden = state.family !== "youtube";
      document.getElementById("cell-clips").hidden = true;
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
      return [splitName(p.eval_split), splitName(p.train_split), p.relation, LEVEL_WORDS[p.level] || p.level,
              fmt(p.eval_items_affected) + " of " + fmt(p.eval_split_size), pct(p.eval_items_affected, p.eval_split_size)];
    });
  listTable("benchmark-table", "Benchmark clips that share a source with another benchmark",
            [{ label: "benchmark" }, { label: "shares a source with" }, { label: "relation" }, { label: "match" },
             { label: "clips", num: true }, { label: "share", num: true }], pairRows);

  // Coverage -------------------------------------------------------------------------------------------------------
  var listRows = data.coverage.wavcaps.map(function (r) {
    return [splitName(r.eval_split), splitName(r.train_split), r.list_name === "wavcaps_any" ? "any of the three" : r.list_name,
            fmt(r.eval_items_affected), fmt(r.covered), fmt(r.eval_items_affected - r.covered)];
  });
  listTable("coverage-table", "WavCaps exclusion lists",
            [{ label: "benchmark" }, { label: "WavCaps part" }, { label: "list" }, { label: "affected", num: true },
             { label: "on the list", num: true }, { label: "not on it", num: true }], listRows);
  listTable("dcase-table", "DCASE 2024's forbidden Freesound IDs",
            [{ label: "split" }, { label: "list" }, { label: "clips on the list", num: true },
             { label: "recordings", num: true }],
            data.coverage.dcase.map(function (r) { return [r.eval_split, r.list_name, fmt(r.eval_items), fmt(r.sources)]; }));

  // Published numbers ----------------------------------------------------------------------------------------------
  (function () {
    var table = document.getElementById("published-table");
    table.appendChild(el("caption", { text: "Clip and list counts" }));
    table.appendChild(el("thead", {}, [el("tr", {}, [
      el("th", { scope: "col", text: "Comparison" }), el("th", { scope: "col", className: "num", text: "Published" }),
      el("th", { scope: "col", className: "num", text: "Ours" })])]));
    var body = el("tbody");
    var listNames = {
      "wavcaps_list listed": "Recordings on the WavCaps list",
      "wavcaps_list derived": "WavCaps matches with ESC-50 or UrbanSound8K",
      "wavcaps_list both": "Matching recordings on the list"
    };
    (data.published || []).slice().sort(function (a, b) {
      return Number(b.key.startsWith("fsd50k_train x ")) - Number(a.key.startsWith("fsd50k_train x "));
    }).forEach(function (row) {
      var title = listNames[row.key] || row.key.replace(/ (sound_id|video)$/, "").replace(/^pengi /, "Pengi · ")
        .replace(/\w+/g, splitName).replace(" x ", " × ");
      body.appendChild(el("tr", {}, [
        el("td", {}, [el("details", {}, [
          el("summary", { text: title }),
          el("code", { text: row.key }),
          el("span", { className: "muted", text: row.citation })
        ])]),
        el("td", { className: "num", text: fmt(row.published) }),
        el("td", { className: row.matches ? "num" : "num differs", text: fmt(row.relate) + (row.matches ? "" : " (differs)") })]));
    });
    table.appendChild(body);
  })();

  // Tiers ----------------------------------------------------------------------------------------------------------
  var tier2 = data.tier2;
  document.getElementById("tiers").textContent = tier2
    ? "Tiers on this page: tier 1 and 1b, shared recordings and videos, and tier 2, a shared uploader and class."
    : "Tiers on this page: tier 1 and 1b only. Every count comes from a shared recording or video; tier 2, a shared uploader and class, is not included.";
  document.getElementById("tier2").hidden = !tier2;
  if (tier2) {
    listTable("tier2-table", "Benchmark clips reached only through an uploader who uploaded a training clip of the same class",
              [{ label: "benchmark" }, { label: "training splits" }, { label: "clips", num: true }, { label: "recordings", num: true },
               { label: "clips with no known uploader", num: true }],
              (tier2.rows || []).map(function (r) {
                return [r.eval_split, (r.train || []).join(", "), fmt(r.eval_items_affected), fmt(r.eval_recordings),
                        r.eval_items_no_uploader == null ? "" : fmt(r.eval_items_no_uploader)];
              }));
  }

  // The first worked path, drawn by relate.viz ------------------------------------------------------------------
  if (data.path_view) {
    document.getElementById("path-frame").setAttribute("src", data.path_view.file);
    document.getElementById("path-caption").textContent = "The path through " + data.path_view.uid +
      ", drawn by relate.viz render_html: the clip, its source, the clips of other splits cut from it, and the models that say they trained on those splits.";
    document.getElementById("path-figure").hidden = false;
  }

  // Provenance: every figure names its query file and a command that reruns it ----------------------------------
  Array.prototype.forEach.call(document.querySelectorAll("[data-figure]"), function (node) {
    var figure = (data.figures || {})[node.getAttribute("data-figure")];
    if (!figure) { node.hidden = true; return; }
    var details = el("details", {}, [
      el("summary", { text: "Reproduce with " + figure.query_file }),
      el("pre", {}, [el("code", { text: figure.command })])
    ]);
    if (figure.statement) details.appendChild(el("pre", {}, [el("code", { text: figure.statement })]));
    node.appendChild(details);
  });

  // Footer and banner ----------------------------------------------------------------------------------------------
  document.getElementById("fixture-banner").hidden = !data.store.fixture;
  document.getElementById("store-meta").textContent = "Data: " + data.store.file + " (" + fmt(data.store.nodes) +
    " nodes, " + fmt(data.store.relationships) + " relationships, SHA-256 " + data.store.sha256.slice(0, 12) +
    "…). Exported from Relate " + data.relate_version + " at commit " + (data.commit ? data.commit.slice(0, 12) : "unknown") +
    " with python -m crosstalk.export_page.";
})();
