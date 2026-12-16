import csv
import hashlib
import io
import json
from html.parser import HTMLParser

from audit_browser import stage
from test_pages_browser import _drive


DRIVER = r"""<!doctype html>
<meta charset="utf-8">
<script type="module">
async function exercise() {
  const worker = new Worker("/crosstalk/audit/file-worker.mjs", {type:"module"});
  let runId = 0;
  const reply = () => new Promise((resolve, reject) => {
    worker.onmessage = e => {
      if (e.data.type === "error") reject(new Error(e.data.code));
      else if (e.data.runId === runId || e.data.type === "ready") resolve(e.data);
      else reject(new Error("Stale result"));
    };
    worker.onerror = () => reject(new Error("Worker load failed"));
  });
  const send = (type, fields = {}) => {
    worker.postMessage({type, runId:++runId, ...fields});
    return reply();
  };
  const file = (role, text) => send("map", {role, file:new File([text], "private-file.csv")});
  const save = async (format, includeLabels = false) => {
    const {filename, blob} = await send("export", {format, includeLabels});
    return [filename, await blob.text()];
  };
  await reply();
  const label = '=1+1 <img src=x onerror=alert(1)> Ω';
  await file("input", "sound_id,private-column,fold\n" +
    "0987654321," + label + ",one\n987654321,,two\n5,Missing,one\n6," + label + ", \n");
  await send("map", {role:"input", mapping:{id:0,label:1,fold:2}});
  await file("ref_1", "sound_id\n987654321\n6\n");
  await file("ref_2", "sound_id\n987654321\n");
  const {groups} = await send("compare");
  const out = {groups, csv:await save("csv"), json:await save("json"), html:await save("html"),
    named:await save("json", true), namedHtml:await save("html", true)};
  const signed = await send("export", {format:"json", includeHashes:true});
  out.hashed = await signed.blob.text();
  const group = {dimension:"class", index:0};
  out.subset = (await send("page", {group})).rows.map(row => row.number);
  out.both = (await send("page", {group, reference:"ref_2"})).rows.map(row => row.number);
  out.missing = (await send("page", {group:{dimension:"fold",index:2}})).rows.map(row => row.number);
  await file("ref_2", "sound_id\n987654321\nNot found\n");
  await send("compare");
  out.partial = [await save("csv"), await save("json"), await save("html")];
  await file("input", "sound_id\n987654321\n");
  await send("compare");
  out.onlyHits = await save("json");
  await file("ref_2", "sound_id\n7\n");
  await file("input", "sound_id\n\n5\n");
  await send("compare");
  out.blank = await save("json");
  worker.terminate();
  return out;
}
exercise().catch(e => ({error:e.message})).then(result =>
  fetch("/result", {method:"POST", body:JSON.stringify(result)}));
</script>"""


class OfflineReport(HTMLParser):
    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "img", "iframe", "object", "form", "link", "base", "embed", "svg"}
        assert not any(name.startswith("on") or name in {"src", "href", "action"} for name, _ in attrs)


def test_reports_round_trip(tmp_path):
    root = tmp_path / "site"
    stage(root)
    (root / "_driver.html").write_text(DRIVER, encoding="utf-8")
    seen = _drive(tmp_path, root)
    assert "error" not in seen, seen.get("error")
    assert [seen[k][0] for k in ("csv", "json", "html")] == ["review.csv", "summary.json", "report.html"]
    assert list(csv.reader(io.StringIO(seen["csv"][1]))) == [
        ["row_number", "status", "reason", "matched_refs", "duplicate_of"],
        ["1", "match", "shared_recording", "ref_1|ref_2", ""],
        ["2", "match", "shared_recording", "ref_1|ref_2", "1"],
        ["3", "no_match", "absent_from_selected_refs", "", ""],
        ["4", "match", "shared_recording", "ref_1", ""],
    ]
    for key in ("csv", "json", "html"):
        for private in ("private-file", "private-column", "987654321", "=1+1", "Ω", "onerror"):
            assert private not in seen[key][1]
    for key in ("html", "namedHtml"):
        OfflineReport().feed(seen[key][1])
    assert "Ω" in seen["namedHtml"][1]
    summary = json.loads(seen["json"][1])
    assert summary["schema_version"] == 1 and summary["complete"] is True
    assert "fingerprints" not in summary
    hashed = json.loads(seen["hashed"])
    fingerprints = hashed.pop("fingerprints")
    assert fingerprints["ref_2"] == hashlib.sha256(b"sound_id\n987654321\n").hexdigest()
    assert hashed == summary
    assert summary["coverage"]["input"]["distinct"] == 3
    assert summary["totals"] == dict(total=4, matched=3, distinct=2, unmatched=1,
                                     unresolved=0, duplicates=1, remaining=1)
    assert summary["reasons"] == {"shared_recording": 3, "absent_from_selected_refs": 1}
    groups = json.loads(seen["named"][1])["groups"]
    assert groups == seen["groups"]
    assert [g["label"] for g in groups["class"]] == ["=1+1 <img src=x onerror=alert(1)> Ω", None, "Missing"]
    for dimension in ("class", "fold"):
        for key in ("total", "matched", "unresolved", "remaining"):
            assert sum(g[key] for g in groups[dimension]) == summary["totals"][key]
    assert seen["subset"] == [1, 4]
    assert seen["both"] == [1]
    assert seen["missing"] == [4]
    review, data, report = seen["partial"]
    assert review[0] == "review.partial.csv"
    assert list(csv.reader(io.StringIO(review[1])))[3] == ["3", "unresolved", "reference_incomplete", "", ""]
    assert "partial" in report[1].lower()
    partial = json.loads(data[1])
    assert partial["totals"]["unresolved"] == 1
    for dimension in ("class", "fold"):
        assert all(g["remaining"] is None for g in partial["groups"][dimension])
    for text in (data[1], seen["onlyHits"][1], seen["blank"][1]):
        parsed = json.loads(text)
        assert parsed["complete"] is False and parsed["totals"]["remaining"] is None


PAGE = r"""<!doctype html>
<meta charset="utf-8">
<iframe width="390" height="840"></iframe>
<script>
const frame = document.querySelector("iframe");
async function run() {
  const doc = frame.contentDocument;
  const get = id => doc.getElementById(id);
  const wait = async fn => {
    for (let i = 0; i < 200; i++) {
      if (fn()) return;
      await new Promise(resolve => setTimeout(resolve, 25));
    }
    throw new Error("Comparison did not finish");
  };
  const ready = () => !get("file-controls").disabled;
  await wait(() => !get("use-files").disabled);
  get("use-files").click();
  await wait(ready);
  for (const [role, csv] of [["input", "sound_id,class\n1,private-label\n2,rain\n1,private-label\n"],
                             ["ref_1", "sound_id\n1\n"]]) {
    const transfer = new DataTransfer();
    transfer.items.add(new File([csv], role + ".csv"));
    const picker = get("file-" + role);
    picker.files = transfer.files;
    picker.dispatchEvent(new Event("change"));
    await wait(ready);
  }
  get("label-input").value = "1";
  get("label-input").dispatchEvent(new Event("change", {bubbles:true}));
  await wait(ready);
  get("run-check").click();
  await wait(() => !get("file-result").hidden);
  get("impact-title").click();
  const groups = Array.from(get("group-rows").rows, r => Array.from(r.cells, c => c.textContent));
  const fits = doc.documentElement.scrollWidth <= frame.clientWidth;
  get("group-rows").querySelector("button").click();
  await wait(() => get("review-rows").rows.length === 2);
  const rows = Array.from(get("review-rows").rows, r => r.cells[0].textContent);
  get("downloads").open = true;
  const defaults = [get("report-labels").checked, get("report-hashes").checked];
  get("report-labels").click();
  get("report-hashes").click();
  const formats = Array.from(get("downloads").querySelectorAll("button:enabled"), b => b.dataset.format);
  get("edit-files").click();
  const cleared = get("export-options").disabled && !get("report-labels").checked &&
    !get("report-hashes").checked && !doc.body.textContent.includes("private-label");
  get("file-reset").click();
  return {groups, fits, rows, defaults, formats, cleared, hidden:get("file-result").hidden};
}
frame.onload = () => run().catch(e => ({error:e.message})).then(result =>
  fetch("/result", {method:"POST", body:JSON.stringify(result)}));
frame.src = "/crosstalk/audit/";
</script>"""


def test_group_selection_and_private_options(tmp_path):
    root = tmp_path / "site"
    stage(root)
    (root / "_driver.html").write_text(PAGE, encoding="utf-8")
    seen = _drive(tmp_path, root)
    assert "error" not in seen, seen
    assert seen["groups"] == [["private-label", "2", "2", "0", "0"], ["rain", "1", "0", "0", "1"]]
    assert seen["rows"] == ["1", "3"]
    assert seen["formats"] == ["html", "csv", "json"]
    assert seen["defaults"] == [False, False]
    assert seen["fits"] and seen["cleared"] and seen["hidden"]
