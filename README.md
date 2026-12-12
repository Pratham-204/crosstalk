# Crosstalk

Crosstalk is one Relate store about audio datasets. It records which training splits and benchmarks cut their clips
from the same Freesound recording or the same YouTube video. It also records which papers say they trained on one
and report results on the other. For example, 399 of ESC-50's 2,000 clips share a Freesound recording with FSD50K's
training split. Every count it gives is a contamination risk. It is exposure, not effect: it shows which benchmark
clips a model may have heard, not how much any score moved.

The demo page is live at https://pratham-204.github.io/crosstalk/. The same page is
[site/index.html](site/index.html) in this repository, and it opens from disk with no server and nothing to install.

The [query page](https://pratham-204.github.io/crosstalk/query.html) runs Relate itself in your browser. You type
Cypher, and it answers from a proof subgraph, the part of the store behind the lead figures, with nothing to install.

## Use case

Audio benchmarks are cut from the same public pools. ESC-50, UrbanSound8K, FSD50K, Clotho and WavCaps take clips from
Freesound. AudioSet, VGGSound and AudioCaps take clips from YouTube. When a training set and a benchmark hold clips of
one source recording, a model trained on that set may have heard the recording behind a clip it is tested on. That
is a contamination risk.

Dataset and model authors know this, and their fixes are scattered. WavCaps publishes exclusion lists for the
benchmarks it evaluates on. LAION-CLAP's appendix publishes an overlap table. MMAudio removes overlapping videos and
writes that "this data contamination is not yet addressed in the video-to-audio community". DCASE 2024 keeps 2,079
Freesound IDs out of training, and 1,983 of them are recordings in this store. None of these joins the overlaps
across datasets and models, and none can be queried.

Crosstalk joins them in one graph and shows its work:

- Every claim is a path: benchmark split, benchmark clip, source recording or video, training clip, training split,
  and the papers that say they trained on that split.
- The graph reproduces published numbers exactly. For example, 399 of ESC-50's 2,000 clips share a Freesound recording
  with FSD50K's training split, the count in LAION-CLAP's appendix. `crosstalk check` compares 15 published numbers
  with the store.
- Every rebuild checks Relate's counts against a separate recount in plain Python, and stops if they differ.

It is for an audio researcher choosing training data or reading a paper's results, and for a dataset maintainer
writing an exclusion list.

What Crosstalk does not say: that any score moved, or by how much. An overlap between two benchmarks is reported as
benchmark overlap, not as a contamination risk. A paper's own statement about overlap is shown beside the count.

## How it uses Relate

### Mode

A single file. The whole graph is `data/crosstalk.rl` (79.7 MB), committed to this repository and always opened
read-only.

The query page adds Relate's WebAssembly build. It holds a proof subgraph of that file in memory, in the browser.

### Why this mode

- One file can be inspected, hashed and shipped in git. A judge explores it without building anything.
- The CLI, the MCP server, Bolt and the HTTP Query API all open that same file read-only, so every surface gives the
  same answer. `crosstalk query` works beside a running `crosstalk serve`.
- The graph is small enough to sit in memory. Opening the store and running a first query peaks at about 1.6 GB.
- The WebAssembly build runs in the visitor's browser, so anyone can run Cypher on the proof subgraph from a link,
  with no install and no server of ours.

What Crosstalk uses from Relate:

| Relate feature | Where |
|---|---|
| `relate import` | `crosstalk build` loads the CSV rows into a new store in one call. |
| Cypher query files | [queries/](queries) holds every query behind a figure. They use joins only. |
| The `relate-db` Python package | `crosstalk audit`, `crosstalk explain`, the two manifest commands and the build's checks open the store in process. |
| `relate serve` | `crosstalk serve` exposes the HTTP Query API, Bolt and MCP on 127.0.0.1. |
| `relate query` | `crosstalk query` runs one statement read-only. |
| relate-wasm, the WebAssembly build | The [query page](site/query.html) loads relate-wasm 1.6.0 and the proof subgraph, and runs the Cypher you type. It only reads, and it sends your statements nowhere. |

### What the graph models

```text
(:Clip)-[:IN_SPLIT]->(:Split)                 a clip belongs to one split of one dataset
(:Clip)-[:CUT_FROM]->(:Recording)             a Freesound recording, by its integer ID
(:Clip)-[:FROM_VIDEO]->(:Video)               a YouTube video, by its ID
(:Recording)-[:UPLOADED_BY]->(:Uploader)      a hashed key, never a name
(:ExclusionList)-[:LISTS]->(:Recording|:Video)  the lists WavCaps and DCASE 2024 published
(:Model)-[:TRAINED_ON]->(:Split)              with the paper's sentence, its URL, status and coverage
(:Model)-[:REPORTS]->(:Split)                 with the metric, the value and the paper's own caveat
(:Model)-[:APPLIED]->(:ExclusionList)         papers that say they applied a list
(:Model)-[:CLEANED_AGAINST]->(:Split)         papers that say they removed overlaps with a benchmark
```

The store holds 1,316,360 nodes and 1,967,817 relationships: 18 splits of 8 datasets, 4 exclusion lists and 10
models. The splits carry 9 `dataset` values, because WavCaps is stored as two, its Freesound part and its YouTube
part. Two clips share a source when they point at the same `Recording` or the same `Video`. That is one hop each
way, which is why this is a graph question:

```cypher
MATCH (:Split {name: 'fsd50k_train'})<-[:IN_SPLIT]-(:Clip)-[:CUT_FROM]->(r:Recording)
      <-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(:Split {name: 'esc50'})
RETURN count(DISTINCT e) AS affected
```

Those counts come from a shared Freesound recording or a shared YouTube video. The demo page calls these tier 1 and
1b. Tier 2 is a weaker signal with its own table on the page: a benchmark clip with no shared recording whose
uploader also uploaded a training clip of the same sound class. It is a risk signal, not a shared recording. Against FSD50K's development
set it reaches 283 ESC-50 clips from 189 recordings and 1,356 UrbanSound8K slices from 196 recordings. Both counts
are floors. For 1,259 UrbanSound8K slices no dataset names the uploader, so the hop cannot check them.
[Query 04](queries/04-uploader-hop.cypher) counts it, and [class_map.csv](class_map.csv) maps each benchmark class
to the AudioSet labels FSD50K uses.

[schema.md](schema.md) has every property and the row formats.

## Setup and run

You need Python 3.11 or newer and about 2 GB of free memory. Windows, macOS and Linux work. On Linux, relate needs
glibc 2.35 or newer.

### Explore the shipped store

macOS and Linux:

```bash
git clone https://github.com/Pratham-204/crosstalk
cd crosstalk
python -m venv .venv
source .venv/bin/activate
pip install -e .
bash scripts/install-relate.sh
crosstalk audit --train fsd50k_train --eval esc50
```

Windows PowerShell:

```powershell
git clone https://github.com/Pratham-204/crosstalk
cd crosstalk
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
powershell -ExecutionPolicy Bypass -File scripts\install-relate.ps1
crosstalk audit --train fsd50k_train --eval esc50
```

The install script puts relate 1.5.0 in `.relate/bin` and checks it against the release's SHA-256 file. The audit's
answer starts with this line:

```text
esc50: 399 of 2,000 clips (19.9%) share a source with a clip of fsd50k_train.
```

Every command also writes its log lines to stderr as JSON. Each command opens the store again, which takes about 5
seconds. More to try:

```bash
crosstalk explain esc50:1-101336-A-30.wav
crosstalk model Pengi
crosstalk query "MATCH (:Split {name: 'fsd50k_train'})<-[:IN_SPLIT]-(:Clip)-[:CUT_FROM]->(:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(:Split {name: 'esc50'}) RETURN count(DISTINCT e) AS affected"
crosstalk check --store data/crosstalk.rl
crosstalk serve
```

- `explain` prints the path behind one clip: its recording, the training clips cut from that recording, and the
  papers that say they trained on those splits.
- `model` prints what one paper's stated training data shares with each benchmark it reports, with the paper's own
  sentences beside each count. For Pengi on ESC-50 it gives 486 of 2,000 clips through confirmed whole splits and
  1,800 through all stated splits.
- `query` runs any read-only Cypher statement. The one above returns 399.
- `check` compares 15 published numbers and the two tier 2 counts with the store, and prints one PASS or FAIL line
  for each.
- `serve` serves the store read-only on 127.0.0.1 until you press Ctrl+C: the HTTP Query API on port 7474, Bolt on
  7687 and MCP on 8000.

Two more ways to explore the store:

- **Neo4j Browser.** [docs/browser.md](docs/browser.md) has the command that starts `crosstalk serve` with a login,
  the connection steps and five queries to paste.
- **An agent over MCP.** [.mcp.json](.mcp.json) registers the store with an agent host, which starts its own
  `crosstalk serve` over stdio. [AGENTS.md](AGENTS.md) gives the agent the schema and the query rules. The host must
  find `crosstalk` on its PATH, so start the host from the activated environment.
  [docs/agents.md](docs/agents.md) has example questions with their expected answers. Tested on 11 December 2026
  with Claude Code 2.1.341 and the model Claude Fable 5.2: opened in a fresh clone, it answered the five questions
  in that guide over MCP, and all five answers matched.

### The query page

The hosted [query page](https://pratham-204.github.io/crosstalk/query.html) needs no setup. A browser does not let a
page opened from disk load Relate or the data, so your own copy of [site/query.html](site/query.html) needs a web
server:

```bash
python -m http.server 8080 --bind 127.0.0.1 --directory site
```

Then open http://127.0.0.1:8080/query.html.

The page holds a proof subgraph of 17,435 nodes and 28,133 relationships, not the full store. It has every ESC-50 and
UrbanSound8K clip that shares a Freesound recording with FSD50K train or WavCaps Freesound, those recordings, and the
training clips cut from them. It has every AudioCaps test clip, its YouTube video, and the AudioSet training clip on
that video. It has all 18 splits and all 10 models. A count of those benchmark clips that share a source with one of
those training splits equals the full store's count. Any other count is true only on the subgraph. Its 8 ready-made
queries come from the files in [queries/](queries), and each says whether its answer equals the full store's. The
hosted page downloads about 3.8 MB on a first visit, most of it Relate.

The page's [Trace a clip](https://pratham-204.github.io/crosstalk/query.html#explore) section needs no Cypher. Pick a
benchmark and a training split, and Relate lists the benchmark clips that share a source recording or a YouTube video
with that split. Choose a clip and the page draws its path: the clip, the recording or video, the training clips cut
from it, and the models whose papers say they trained on those splits.

### Rebuild it

```bash
crosstalk fetch
crosstalk build --raw data/raw
```

- `fetch` downloads 21 pinned metadata files (290 MB) into `data/raw/` and checks the SHA-256 of each. No audio is
  downloaded. Five files have a mirror on this repository's release, used when the first address fails.
- `build` turns the files into CSV rows, loads them with `relate import`, and checks the result: Relate's counts
  against the separate recount, the published numbers and the two tier 2 counts. It prints one PASS or FAIL line
  per check. A build that passes every check copies the new store over `data/crosstalk.rl`. A build that fails
  leaves the shipped store as it was.

After the download, the build took 1 minute 57 seconds on one Windows laptop and ended with 495 checks passed.

### A clean manifest

To drop the affected clips from a benchmark and confirm that nothing is left:

```bash
crosstalk clean-manifest --eval esc50 --train fsd50k_train wavcaps_fs --out esc50-clean.csv
crosstalk audit-manifest esc50-clean.csv --train fsd50k_train wavcaps_fs
```

The first command writes the clips of ESC-50 that share no recording with either training split, as CSV with the
columns `uid`, `split` and `clip_id`. The second reads that file and counts the listed clips that still share one.
Both run [query 07](queries/07-audit-manifest.cypher). Each prints its count:

```text
esc50: 2,000 clips, 1,796 dropped, 204 kept
esc50: 0 of 204 listed clips (0.0%) share a source with a clip of fsd50k_train or wavcaps_fs.
```

`audit-manifest` reads any CSV file with a `uid` column, so it also audits a list you wrote yourself. A uid the store
does not hold stops the audit with a message that names it.

### Tests

```bash
pip install -e ".[dev]"
python -m pytest -q -m "not live"
```

### Versions and telemetry

- **Relate is pinned to 1.5.0**, both the binary in `.relate/bin` and the `relate-db` package. The tools run the
  repository's own binary and never a relate on your PATH, because a store written by a newer release does not open
  in an older one.
- **The newest release still reads the store.** CI opens `data/crosstalk.rl` read-only with the newest relate
  release and compares two counts with 1.5.0. On 11 December 2026 that release was 1.6.0. It opened the store and
  returned the same counts.
- **Telemetry is off.** The tools set `DO_NOT_TRACK=1` and `RELATE_TELEMETRY=0` on every relate call. Set
  `DO_NOT_TRACK=1` yourself if you run `.relate/bin/relate` directly.
- **The query page runs relate-wasm 1.6.0.** [site/vendor/relate-wasm](site/vendor/relate-wasm) holds the three
  files the page loads, byte for byte as the npm package `@relate/relate-wasm` ships them, so the page asks no other
  site for anything. The store and every figure on the main page come from Relate 1.5.0.

## Where the data lives

| Path | What it is |
|---|---|
| `data/crosstalk.rl` | The shipped store. 79,720,448 bytes, SHA-256 `8fb5943266d5d7dd1c9927c02caa82480e8b57a7e1cc40d775c7deb7d37d8ff4`. |
| `sources.json` | The 21 upstream metadata files: address, SHA-256, size and licence of each. |
| `data/raw/` | Where `crosstalk fetch` puts those files. Not committed. |
| `build/` | The CSV rows and the store a rebuild makes before it is checked. Not committed. |
| `models/models.csv` | What each paper says it trained on and reported, with the quoted sentence and its URL. |
| `oracle/` | The separate recount: `expected.json` and `model_unions.json` are its answers. |
| `queries/` | The Cypher file behind every figure. |
| `fixtures/tiny.rl` | A 24-clip store the tests run on. |
| `site/` | The demo page, the query page and the data exported for them. |
| `site/subgraph/` | The proof subgraph the query page loads, written by `crosstalk/export_subgraph.py` from the shipped store. |
| `site/vendor/relate-wasm/` | Relate's WebAssembly build, version 1.6.0, with its licence and notices. |

The store holds IDs and split membership only. It holds no audio, captions, descriptions or tags, and no uploader
names. An uploader appears as a hashed key. The proof subgraph holds no uploader key and no Clotho clip.

## Licence

The code is under the Apache License 2.0, in [LICENSE](LICENSE). The datasets are not: each keeps its own terms,
and some allow academic use only. [DATA_LICENSES.md](DATA_LICENSES.md) lists them.

Two parts of `site/` carry terms of their own:

- [site/vendor/relate-wasm](site/vendor/relate-wasm) is Relate's WebAssembly build, under the Apache License 2.0. Its
  `LICENSE` and `THIRDPARTY-NOTICES.md` are in that folder, and its `VERSION` file names the package and the SHA-256
  of each file.
- [site/path.html](site/path.html) is the graph view of one path, drawn by Relate's `relate.viz`. The stylesheet
  bundled inside it has a notice from Neo4j Sweden AB under the GNU General Public License, version 3 or later. The
  notice stays in the file as Relate wrote it.
