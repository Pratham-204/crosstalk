import {input, first, second} from "./sample.mjs";
import {readRows, compare} from "./match.mjs";

const rows = readRows(input);
const ref1 = readRows(first);
const ref2 = readRows(second);

self.onmessage = ({data: {runId, include, type}}) => {
  try {
    const selected = include ? ref2 : ref2.filter(row => row.id !== "1003");
    if (type === "preview") {
      postMessage({type: "ready", runId, rows, refs: [ref1, ref2].map(list => list.map(row => row.id)),
        files: [input, first, second]});
      return;
    }
    if (type !== "compare") throw new Error("invalid_request");
    postMessage({type: "progress", runId, count: rows.length});
    const result = compare(rows, {ref_1: ref1, ref_2: selected});
    const reference = include ? second : "sound_id\n" + selected.map(row => row.id + "\n").join("");
    postMessage({type: "result", runId, ...result, reference, ids: selected.map(row => row.id)});
  } catch {
    postMessage({type: "error", runId, code: "sample_invalid"});
  }
};
