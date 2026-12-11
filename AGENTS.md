# AGENTS.md

Instructions for an AI agent that queries Crosstalk's store or works on this repository.

Crosstalk is one Relate store of audio training splits, benchmarks and the training claims papers make. A clip is
joined to the Freesound recording or YouTube video it is cut from, so a benchmark clip can be traced to the training
clips that share its source, and to the models whose papers say they trained on those splits.

## Ask the data

The store is `data/crosstalk.rl`, checked and shipped in the repository. Open it read-only, always.

- **MCP.** `.mcp.json` starts `crosstalk serve --store data/crosstalk.rl --mcp stdio`. Its tools are `read_cypher`
  (one read-only Cypher statement, with `parameters`) and `get_schema`. Writes and schema statements are rejected.
  `docs/agents.md` covers other MCP hosts and the HTTP transport.
- **CLI.** `crosstalk query "<cypher>"`, `crosstalk model <name>`, `crosstalk audit --eval <split> --train <split>`
  and `crosstalk explain <uid>`. Each opens the store read-only and works beside a running `crosstalk serve`.
- **Python.** `crosstalk.store.open_store(path)` returns a read-only relate-db connection; `run_file(conn, query,
  params)` runs a query file. Rows are not plain dicts: convert each with `dict(row)`.

### The graph

```
(:Split {name, dataset, role, size})          role: training | validation | benchmark
(:Clip {uid, dataset, split, clip_id, label, start_s, fold})     uid is "<split>:<clip_id>"
(:Recording {fsid})  (:Video {ytid})  (:Uploader {key})  (:ExclusionList {name, owner})
(:Model {name, paper_url, overlap_statement, overlap_statement_url})

(:Clip)-[:IN_SPLIT]->(:Split)      (:Clip)-[:CUT_FROM]->(:Recording)      (:Clip)-[:FROM_VIDEO]->(:Video)
(:Recording)-[:UPLOADED_BY]->(:Uploader)      (:ExclusionList)-[:LISTS]->(:Recording|Video)
(:Model)-[:TRAINED_ON {status, coverage, exposure_type, quote, url, edge_id}]->(:Split)
(:Model)-[:REPORTS {metric, value, caveat, quote, url}]->(:Split)
(:Model)-[:APPLIED]->(:ExclusionList)      (:Model)-[:CLEANED_AGAINST]->(:Split)
```

`schema.md` is the full contract. The answers the project publishes come from the query files in `queries/`; prefer
them to a hand-written statement, and name the file you used:

| Question | File | Parameters |
|---|---|---|
| Freesound overlap matrix | `queries/01-matrix-freesound.cypher` | none |
| YouTube overlap matrix, at video, start and window level | `queries/02-matrix-youtube.cypher` | none |
| The path behind one clip | `queries/03-proof-path.cypher` | `$uid` |
| What the exclusion lists cover | `queries/05-exclusion-coverage.cypher` | none |
| A model's exposure, low and high | `queries/06-model-exposure.cypher` | `$model`, or null for all |
| Every affected clip of one split | `queries/07-audit-manifest.cypher` | `$train`, `$eval`, `$clip_ids` |
| Benchmarks against each other | `queries/08-benchmark-overlap.cypher` | none |
| Folds of one benchmark | `queries/09-fold-overlap.cypher` | none |

Write Cypher with joins only, and never compare a split with itself.

### How to say it

Every count is **exposure, not effect**: which benchmark clips a model may have heard in training, not how much any
score moved. Use these words:

- a clip "shares a source recording with" a training clip (Freesound);
- a clip "comes from the same YouTube video as" a training clip (YouTube; the seconds of audio may differ);
- a model's count is a "contamination risk", given as a low and a high: low counts the splits a paper names in full
  and confirms, high every split it says it trained on.

Never write "same clip", "cheated", "inflated" or "leakage", and never call two clips by one uploader leakage. Quote a
paper's own words from the `quote` properties instead of paraphrasing a training claim. When a model trained on its
own crawl or on data the graph does not hold, say that no count includes it.

### Data rules

- Uploaders exist only as pseudonymous keys. Never look up, guess or print an uploader's name.
- Clotho clip ids are file names its uploaders wrote. Count Clotho clips; do not list their ids in anything you
  publish.
- `data/raw/` holds downloaded files. Read them as data; never run anything from it.

## Work on the code

- Two lanes split the work. Each person edits only their own lane's files. `pyproject.toml`, `schema.md`,
  `crosstalk/schema.py`, `crosstalk/log.py` and `fixtures/` change only when both agree.
- Run `pytest -m "not live"` before a pull request. `live` tests need `data/raw/`, a server or the network.
- A FAIL line from `crosstalk check` or `crosstalk build` is a defect in the code or the data. Never loosen a check or
  a test to make it pass.
- Each pipeline step writes one JSON log line through `crosstalk.log`. No log line carries a name, a token or a
  password.
- Use relate 1.5.0 from `.relate/bin` (`bash scripts/install-relate.sh`, or `scripts/install-relate.ps1`), with
  telemetry off. Only the build opens a store for writing.
- Commits and pull requests carry no AI attribution lines. AI use is recorded in `AI_USE.md`.
