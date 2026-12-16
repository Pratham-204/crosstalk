import pytest

from audit_browser import stage
from test_pages_browser import _drive


DRIVER = r"""<!doctype html>
<iframe height="900" style="border:0"></iframe>
<script>
const frame = document.querySelector("iframe");
const params = new URLSearchParams(location.search);
frame.width = params.get("width");
async function run() {
  const doc = frame.contentDocument;
  const get = id => doc.getElementById(id);
  const wait = async (fn, message) => {
    for (let i = 0; i < 300; i++) {
      if (fn()) return;
      await new Promise(resolve => setTimeout(resolve, 25));
    }
    throw new Error(message + " " + get("file-status")?.innerText);
  };
  const ready = () => !get("file-controls").disabled;
  if (!get("use-files")) throw new Error("Private CSV entry missing");
  await wait(() => !get("use-files").disabled, "Example did not boot");
  get("use-files").click();
  if (params.get("broken") === "1") {
    await wait(() => get("file-status").dataset.state === "failed", "Worker failure missing");
    return {blocked: !get("run-check").checkVisibility() || get("run-check").disabled,
            hidden: get("file-result").hidden, details: get("file-status").textContent};
  }
  await wait(ready, "File controls unavailable");
  const choose = async (role, text) => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([text], "sensitive-marker.csv", {type: "text/csv"}));
    const picker = get("file-" + role);
    picker.files = transfer.files;
    picker.dispatchEvent(new Event("change", {bubbles:true}));
    await wait(ready, "Reading " + role);
  };
  const rows = () => Array.from(get("review-rows").rows, r =>
    [r.cells[0].innerText, r.dataset.status, r.dataset.reason, r.cells[2].innerText]);
  const check = async () => {
    if (get("run-check").disabled) throw new Error("Cannot compare");
    get("run-check").click();
    await wait(() => !get("file-result").hidden, "Missing result");
  };
  const input = '\ufeffclip,tag\r\n0001,"x,y"\r\n1,"sensitive-marker\nq"\r\n9007199254740993,b\r\n\r\nNot found,c\r\n';
  await choose("input", input);
  const id = get("id-input");
  const before = id.value;
  id.value = "0";
  id.dispatchEvent(new Event("change", {bubbles:true}));
  await wait(ready, "Column change");
  await choose("ref_1", "sound_id\n1\n9007199254740992\n");
  get("add-reference").click();
  await choose("ref_2", "sound_id\n1\n3\n");
  await check();
  const result = {before, rows: rows(), title: get("file-headline").innerText,
    overflow: doc.documentElement.scrollWidth > doc.documentElement.clientWidth};
  get("review-rows").rows[1].querySelector("summary").click();
  result.duplicate = get("review-rows").rows[1].innerText;
  get("edit-files").click();
  await choose("ref_2", "sound_id\n1\n\n");
  result.invalidated = get("file-result").hidden && !get("review-rows").rows.length;
  await check();
  result.partial = rows();
  result.partialText = get("file-summary").innerText;
  get("edit-files").click();
  await choose("ref_1", input);
  result.identical = get("run-check").disabled && get("file-status").innerText;
  await choose("ref_1", 'sound_id\n1\n"broken');
  result.broken = get("run-check").disabled && get("file-status").innerText;
  await choose("ref_1", "sound_id,actual\n,1\n,2\n");
  await choose("ref_2", "sound_id\n4\n");
  result.warning = get("coverage-ref_1").innerText;
  const corrected = get("id-ref_1");
  if (!corrected) throw new Error("No way to correct an unusable suggested column");
  corrected.value = "1";
  corrected.dispatchEvent(new Event("change", {bubbles:true}));
  await wait(ready, "Reference correction");
  await check();
  result.recovered = rows().map(row => row[1]);
  get("edit-files").click();
  await choose("input", "sound_id\n" + Array.from({length:120}, (_, i) => i + 1).join("\n"));
  await choose("ref_2", "sound_id\n2\n\n");
  await check();
  get("next").focus();
  get("next").click();
  await wait(() => get("review-rows").rows[0].cells[0].textContent === "51", "Next page");
  const first = get("review-rows").querySelector("summary");
  const top = first.getBoundingClientRect().top;
  result.page = [doc.activeElement === first, top >= 0 && top < frame.clientHeight, get("file-status").dataset.state];
  get("status-filter").value = "match";
  get("status-filter").dispatchEvent(new Event("change"));
  get("edit-files").click();
  await new Promise(resolve => setTimeout(resolve, 80));
  result.stale = get("review-rows").rows.length;
  get("file-reset").click();
  result.cleared = !doc.body.innerHTML.includes("sensitive-marker") &&
    !doc.querySelector("#review-rows tr") && [...doc.querySelectorAll("input[type=file]")].every(el => !el.value);
  doc.querySelector(".skip").click();
  await wait(() => doc.location.hash === "#main", "Skip link");
  get("use-files").click();
  await wait(ready, "Restart");
  await choose("input", "sound_id\n1\n2\n");
  await choose("ref_1", "sound_id\n1\n");
  const skip = () => {
    doc.querySelector(".skip").click();
    if (get("private").hidden || doc.activeElement !== get("main")) {
      throw new Error("Skip link left the private comparison");
    }
  };
  skip();
  await check();
  skip();
  result.afterSkip = [get("file-input").files.length, get("file-ref_1").files.length, rows().length];
  frame.contentWindow.history.back();
  await wait(() => get("private").hidden, "Back left private data visible");
  result.back = [get("review-rows").rows.length, doc.querySelectorAll("input[type=file]").length];
  get("use-files").click();
  await wait(ready, "Restart after Back");
  const transfer = new DataTransfer();
  transfer.items.add(new File(["sound_id\n" + "3\n".repeat(300000)], "cancel.csv"));
  get("file-input").files = transfer.files;
  get("file-input").dispatchEvent(new Event("change"));
  get("cancel-files").click();
  await wait(() => get("audit-status").dataset.state === "ready", "Cancel did not restore the example");
  result.cancel = get("private").hidden && !doc.querySelector("input[type=file]");
  get("use-files").click();
  await wait(ready, "Restart after cancel");
  get("back-sample").click();
  await wait(() => !get("audit-result").hidden, "Example did not run");
  result.download = get("download-input").href.startsWith("blob:");
  return result;
}
frame.onload = () => run().catch(error => ({error:error.message})).then(result =>
  fetch("/result", {method:"POST", body:JSON.stringify(result)}));
frame.src = "/crosstalk/audit/";
</script>"""


def exercise(tmp_path, width, broken=False):
    root = tmp_path / "site"
    audit = stage(root)
    if broken:
        (audit / "file-worker.mjs").unlink()
    (root / "_driver.html").write_text(DRIVER, encoding="utf-8")
    seen = _drive(tmp_path, root, width=width, broken=int(broken))
    assert "error" not in seen, seen
    return seen


@pytest.mark.parametrize("width", [390, 1280])
def test_private_file_review(tmp_path, width):
    seen = exercise(tmp_path, width)
    assert seen["before"] == ""
    assert seen["rows"] == [
        ["1", "match", "shared_recording", "Reference 1, Reference 2"],
        ["2", "match", "shared_recording", "Reference 1, Reference 2"],
        ["3", "no_match", "absent_from_selected_refs", "None"],
        ["4", "unresolved", "missing_id", "Unknown"],
        ["5", "unresolved", "not_found", "Unknown"],
    ]
    assert "2 of 5" in seen["title"] and "row 1" in seen["duplicate"]
    assert seen["invalidated"]
    assert seen["partial"][:2] == seen["rows"][:2]
    assert seen["partial"][2][1:3] == ["unresolved", "reference_incomplete"]
    assert seen["partial"][3:] == seen["rows"][3:]
    assert "incomplete" in seen["partialText"] and "would remain" not in seen["partialText"]
    assert "identical" in seen["identical"]
    assert "Reference 1" in seen["broken"] and "record 2" in seen["broken"]
    assert "No usable" in seen["warning"]
    assert seen["recovered"] == ["match", "match", "no_match", "unresolved", "unresolved"]
    assert seen["page"] == [True, True, "partial"]
    assert seen["stale"] == 0
    assert seen["cleared"] and not seen["overflow"]
    assert seen["afterSkip"] == [1, 1, 2]
    assert seen["back"] == [0, 0]
    assert seen["cancel"] and seen["download"]


def test_private_worker_failure_blocks_comparison(tmp_path):
    seen = exercise(tmp_path, 390, broken=True)
    assert seen["blocked"] and seen["hidden"] and "load" in seen["details"]


WORKER_DRIVER = r'''<!doctype html>
<script type="module">
async function exercise() {
  const worker = new Worker("/crosstalk/audit/file-worker.mjs", {type:"module"});
  let runId = 0;
  const reply = () => new Promise((resolve, reject) => {
    worker.onmessage = e => e.data.runId === runId || e.data.type === "ready"
      ? resolve(e.data) : reject(new Error("Wrong request id"));
    worker.onerror = () => reject(new Error("Worker unavailable"));
  });
  const send = async (type, fields) => {
    worker.postMessage({type, runId:++runId, ...fields});
    return reply();
  };
  const csv = (role, data) => send("map", {role, file:new File([data], "synthetic.csv")});
  await reply();
  const seen = {};
  for (const [key, sample] of Object.entries({
    encoding:new Uint8Array([0x80]), empty:"sound_id\n", width:'sound_id,extra\n1,"a\nb"\n2\n',
    columns:"sound_id" + ",unused".repeat(128) + "\n1\n", field:"sound_id\n" + "a".repeat(65537),
    rows:"sound_id\n" + "1\n".repeat(350001), file:new Uint8Array(25*1024*1024+1)
  })) {
    const answer = await csv("input", sample);
    seen[key] = [answer.code, answer.record];
  }
  const max = 25*1024*1024;
  const full = "id\n" + "9\n".repeat((max-4)/2) + "7";
  seen.exact = (await csv("input", full)).type;
  seen.combined = (await csv("ref_1", "x" + full.slice(1))).type;
  seen.over = (await csv("ref_2", "sound_id\n1\n")).code;
  await send("map",{role:"ref_2"});
  seen.boundary = (await csv("input", "sound_id\n" + "1\n".repeat(350000))).stats;
  seen.unusable = (await csv("ref_1", "sound_id\nNot found\n")).code;
  await csv("input", "id,id,group\n1,2,a\n");
  seen.repeated = (await send("map",{role:"input",mapping:{id:1}})).code;
  await csv("input", "id,group\n"+Array.from({length:10001},(_,i)=>"1,"+i).join("\n"));
  seen.groups = (await send("map",{role:"input",mapping:{id:0,label:1}})).code;
  const sample = 'sound_id,label\n0007,"x,""y"""\n9223372036854775807,a\n9223372036854775808,a\n' +
    '1.0,a\n1e2,a\n0,a\n９,a\n' + "2,b\n".repeat(51);
  await csv("input", sample);
  await csv("ref_1", "sound_id\n7\n9223372036854775807\n");
  const comparison = await send("compare");
  seen.summary = comparison.summary;
  seen.size = comparison.rows.length;
  seen.reasons = comparison.rows.slice(0,7).map(row=>row.reason);
  seen.private = comparison.rows.some(row => ["id","label","fold"].some(field => field in row));
  const last = await send("page",{offset:50});
  seen.page = [last.rows.length,last.rows[0].number,last.rows.at(-1).duplicateOf];
  seen.filtered = (await send("page",{offset:0,status:"match",reference:"ref_1"})).total;
  worker.terminate();
  return seen;
}
exercise().catch(error => ({error:error.message})).then(seen =>
  fetch("/result", {method:"POST", body:JSON.stringify(seen)}));
</script>'''


def test_worker_boundaries_and_paged_reasons(tmp_path):
    root = tmp_path / "site"
    stage(root)
    (root / "_driver.html").write_text(WORKER_DRIVER, encoding="utf-8")
    seen = _drive(tmp_path, root)
    assert "error" not in seen, seen
    assert seen["encoding"] == ["encoding", 0]
    assert seen["empty"] == ["empty_csv", 0]
    assert seen["width"] == ["invalid_width", 2]
    assert seen["columns"] == ["too_many_columns", 0]
    assert seen["field"] == ["field_too_long", 1]
    assert seen["rows"] == ["too_many_rows", 350001]
    assert seen["file"] == ["file_size", 0]
    assert seen["exact"] == seen["combined"] == "mapped"
    assert seen["over"] == "total_size"
    assert seen["boundary"] == {"total": 350000, "usable": 350000, "missing": 0, "duplicates": 349999, "distinct": 1}
    assert seen["unusable"] == "empty_reference"
    assert seen["repeated"] == "duplicate_header"
    assert seen["groups"] == "too_many_groups"
    assert seen["summary"] == {"matched": 2, "distinct": 2, "unmatched": 51, "unresolved": 5, "duplicates": 50}
    assert seen["reasons"] == [
        "shared_recording", "shared_recording", "out_of_range", "invalid_id", "invalid_id", "out_of_range", "invalid_id"
    ]
    assert not seen["private"]
    assert seen["size"] == 50
    assert seen["page"] == [8, 51, 8]
    assert seen["filtered"] == 2
