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
  and `crosstalk explain <uid>`. `crosstalk clean-manifest --eval <split> --train <split> [<split> ...]` writes the
  clips of a split that share no source with the training splits, as CSV, and
  `crosstalk audit-manifest <file> --train <split> [<split> ...]` counts the clips of that file that still share one.
  Each opens the store read-only and works beside a running `crosstalk serve`.
- **Python.** `crosstalk.store.open_store(path)` returns a read-only relate-db connection; `run_file(conn, query,
  params)` runs a query file. Rows are not plain dicts: convert each with `dict(row)`.

### The graph

```
(:Split {name, dataset, family, role, size, matrix_row, matrix_col})   family: freesound | youtube
                                                      role: training | validation | benchmark
(:Clip {uid, dataset, split, clip_id, label, start_s, fold})     uid is "<split>:<clip_id>"
(:Recording {fsid})                                   fsid is an integer
(:Video {ytid, id})  (:Uploader {key, id})            id is the import's key; match on ytid and key
(:ExclusionList {name, owner})
(:Model {name, paper_url, overlap_statement, overlap_statement_url})

(:Clip)-[:IN_SPLIT]->(:Split)      (:Clip)-[:CUT_FROM]->(:Recording)      (:Clip)-[:FROM_VIDEO]->(:Video)
(:Recording)-[:UPLOADED_BY {source}]->(:Uploader)
(:ExclusionList)-[:LISTS]->(:Recording)      (:ExclusionList)-[:LISTS]->(:Video)
(:Model)-[:TRAINED_ON {status, coverage, exposure_type, quote, url, edge_id}]->(:Split)
(:Model)-[:REPORTS {metric, value, setting, caveat, quote, url}]->(:Split)
(:Model)-[:APPLIED {quote, url}]->(:ExclusionList)
(:Model)-[:CLEANED_AGAINST {quote, url}]->(:Split)
```

This block is the whole graph. `get_schema` samples nodes, so its answer can leave out a relationship type or a
property that exists (on the shipped store it can miss `CUT_FROM`, `Clip.fold`, `Clip.label` and `LISTS` to
`Recording`). When the two disagree, trust this block.

`fsid` is an integer. Match it as one: `{fsid: 100038}` finds the recording, while `{fsid: '100038'}` returns no rows
and no error, which reads as "no overlap". Convert a Freesound id you were given as text with `toInteger()` first.

```cypher
// 2 rows: esc50 and wavcaps_fs
MATCH (:Recording {fsid: 100038})<-[:CUT_FROM]-(c:Clip)
RETURN c.split AS split, count(c) AS clips
ORDER BY split
```

`schema.md` is the full contract. The answers the project publishes come from the query files in `queries/`; prefer
them to a hand-written statement, and name the file you used:

| Question | File | Parameters |
|---|---|---|
| Freesound overlap matrix | `queries/01-matrix-freesound.cypher` | none |
| YouTube overlap matrix, at video, start and window level | `queries/02-matrix-youtube.cypher` | none |
| The path behind one clip | `queries/03-proof-path.cypher` | `$uid` |
| Tier 2, a risk signal: benchmark clips with no shared recording whose uploader also uploaded a training clip of the same class | `queries/04-uploader-hop.cypher` | `$class_map` (the rows of `class_map.csv` with a MID, as `{dataset, class, mid}`), `$train`, `$eval` |
| What the exclusion lists cover | `queries/05-exclusion-coverage.cypher` | none |
| A model's exposure, through confirmed whole splits and through all stated splits | `queries/06-model-exposure.cypher` | `$model`, or null for all |
| Every affected clip of one split | `queries/07-audit-manifest.cypher` | `$train`, `$eval`, `$clip_ids` |
| Benchmarks against each other | `queries/08-benchmark-overlap.cypher` | none |
| Folds of one benchmark | `queries/09-fold-overlap.cypher` | none |

Write Cypher with joins only: no `EXISTS`, `COUNT {}`, `COLLECT {}` or `CALL {}` subqueries. Never compare a split
with itself.

`docs/agents.md` lists five questions with the answers the shipped store gives; ask one first to check the connection.

### How to say it

Every count is **exposure, not effect**: which benchmark clips a model may have heard in training, not how much any
score moved. Use these words:

- a clip "shares a source recording with" a training clip (Freesound);
- a clip "comes from the same YouTube video as" a training clip (YouTube; the seconds of audio may differ);
- a model's count is a "contamination risk", given as a range with two named ends: "confirmed whole splits" counts
  the splits a paper names in full and confirms, "all stated splits" every split it says it trained on. A YouTube row
  can be an upper bound or no bound, so neither end is an exact count.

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
