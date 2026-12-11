# Explore Crosstalk in Neo4j Browser

`crosstalk serve` speaks Bolt, including Bolt over WebSocket, which is what Neo4j Browser uses. So the hosted
Neo4j Browser can open the store on your own machine, draw its paths and run any read-only Cypher.

## 1. Serve the store

From the repository root, after `pip install -e .` and `bash scripts/install-relate.sh` (or
`scripts/install-relate.ps1` in PowerShell):

```
RELATE_AUTH=crosstalk:<a password you choose> crosstalk serve
```

In PowerShell: `$env:RELATE_AUTH = "crosstalk:<a password you choose>"; crosstalk serve`.

It opens `data/crosstalk.rl` read-only on 127.0.0.1 and prints where each surface listens:

```
crosstalk serve: crosstalk.rl, read-only, on 127.0.0.1
  Neo4j Browser: open https://browser.neo4j.io and connect to bolt://127.0.0.1:7687 (docs/browser.md)
  HTTP Query API: POST http://127.0.0.1:7474/db/neo4j/query/v2
  MCP: http://127.0.0.1:8000/mcp, streamable HTTP (docs/agents.md)
  User: crosstalk, with the password in RELATE_AUTH
```

Without `RELATE_AUTH`, relate makes a token for the user `relate`, prints it once and keeps it in
`data/crosstalk.rl.auth-token`, which git ignores. Stop the server with Ctrl+C.

## 2. Connect

Open https://browser.neo4j.io. In the connect form:

- Connect URL: `bolt://127.0.0.1:7687`
- Authentication: username and password, the user and password from `RELATE_AUTH`

If `bolt://` does not connect, try `neo4j://127.0.0.1:7687`: the project's first look at relate connected with that
scheme.

Chrome and Edge may ask whether browser.neo4j.io may reach devices on your local network. Allow it: the page is
public and the server is on your own machine, so without that permission the browser blocks the connection.

relate accepts WebSocket connections from loopback pages and from the hosted Browser by default; another page's
origin needs relate's `--ws-allow-origin`.

Browsers tested: Chrome 132 on Windows 11. On 11 December 2026 a person connected the hosted Browser to
`crosstalk serve`, run from a fresh clone, with `bolt://127.0.0.1:7687` and the user and password from `RELATE_AUTH`.
Chrome showed no local network prompt in that run. The five queries below ran in the Browser. The two result tables
downloaded from it, the 18 splits and the 9 ESC-50 rows, match `crosstalk query` on the same store row for row.

Not tried in that run: Edge, and the `neo4j://` scheme. Before it, a script had run the WebSocket upgrade and the
Bolt 4.4 handshake that the Browser makes against `crosstalk serve`.

The server listens on loopback only, so nothing leaves your machine except the Browser page itself, which your
browser loads from neo4j.io.

## 3. Queries to paste

Each statement below runs on the shipped store; the comment says what comes back.

The splits, their roles and sizes:

```cypher
// 18 rows
MATCH (s:Split)
RETURN s.name AS split, s.role AS role, s.size AS size
ORDER BY split
```

One worked path, drawn as a graph: an ESC-50 clip, the Freesound recording it is cut from, and the clips of other
splits cut from the same recording, with their splits.

```cypher
// 2 paths: fsd50k_train and wavcaps_fs
MATCH p = (e:Clip {uid: 'esc50:1-101336-A-30.wav'})-[:CUT_FROM]->(:Recording)<-[:CUT_FROM]-(:Clip)-[:IN_SPLIT]->(:Split)
RETURN p
```

Pengi and the splits its paper says it trained on, drawn with the claims on the edges:

```cypher
// 7 relationships
MATCH p = (:Model {name: 'Pengi'})-[:TRAINED_ON]->(:Split)
RETURN p
```

The count LAION-CLAP's appendix prints for ESC-50 against FSD50K's training split:

```cypher
// 399
MATCH (:Split {name: 'esc50'})<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM]->(:Recording)<-[:CUT_FROM]-(:Clip)-[:IN_SPLIT]->(:Split {name: 'fsd50k_train'})
RETURN count(DISTINCT e) AS esc50_clips
```

The numbers each paper reports on ESC-50:

```cypher
// 9 rows
MATCH (m:Model)-[r:REPORTS]->(:Split {name: 'esc50'})
RETURN m.name AS model, r.metric AS metric, r.value AS value, r.setting AS setting
ORDER BY model, metric, setting
```

The query files in `queries/` hold the project's published answers. Each statement in a file ends with `;`; paste
one statement at a time.

## What the store will not do

Every write fails: the server opened the store read-only. A statement that lists one uploader's recordings returns
pseudonymous keys only; the store holds no uploader names. A count here is exposure, not effect: it says which
benchmark clips a model may have heard in training, not how much any score moved.
