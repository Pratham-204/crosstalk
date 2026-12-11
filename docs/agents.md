# Connect an agent to Crosstalk

The store answers over MCP, so an agent can ask it questions in Cypher. Every surface opens `data/crosstalk.rl`
read-only: an agent can read anything in it and change nothing.

Install first, from the repository root:

```
pip install -e .
bash scripts/install-relate.sh        # or, in PowerShell: scripts/install-relate.ps1
```

## Claude Code, and other hosts that read .mcp.json

`.mcp.json` at the repository root registers one server, `crosstalk`:

```json
{"mcpServers": {"crosstalk": {"command": "crosstalk",
                              "args": ["serve", "--store", "data/crosstalk.rl", "--mcp", "stdio"]}}}
```

The host runs `crosstalk`, so start it from a shell where the virtual environment's `crosstalk` is on PATH (activate
the venv first). The command stays `crosstalk` rather than a path to relate, because the wrapper opens the store
read-only and turns telemetry off.

Open the repository in Claude Code and approve the `crosstalk` server when asked. `CLAUDE.md` loads `AGENTS.md`,
which tells the agent which query file answers which question and which words to use.

Any other MCP host takes the same command: `crosstalk serve --store data/crosstalk.rl --mcp stdio`. JSON-RPC runs on
stdin and stdout; log lines go to stderr. A stdio server needs no password, because only the host that started it
can reach it.

## MCP over HTTP

```
RELATE_AUTH=crosstalk:<a password you choose> crosstalk serve
```

This serves MCP's streamable HTTP transport at `http://127.0.0.1:8000/mcp`, beside the HTTP Query API on 7474 and
Bolt on 7687, on loopback only. Clients send HTTP Basic auth with that user and password. Without `RELATE_AUTH`,
relate makes a token for the user `relate`, prints it once and keeps it in `data/crosstalk.rl.auth-token`, which git
ignores. `--mcp 9000` moves the port; `--http off --bolt off` serves MCP alone.

## The tools

| Tool | Arguments | Returns |
|---|---|---|
| `read_cypher` | `statement`, optional `parameters` and `timeout_seconds` | the rows, as JSON |
| `get_schema` | optional `sample_size` | node labels with their properties, and the relationship types between them |

A write or schema statement comes back as an error.

## Questions to try

Each statement below runs on the shipped store; the count in the comment is what it returns.

How many ESC-50 clips share a source recording with a clip of FSD50K's training split? LAION-CLAP's appendix prints
the same 399.

```cypher
// 399
MATCH (:Split {name: 'esc50'})<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM]->(:Recording)<-[:CUT_FROM]-(:Clip)-[:IN_SPLIT]->(:Split {name: 'fsd50k_train'})
RETURN count(DISTINCT e) AS esc50_clips
```

Which splits does Pengi's paper say it trained on, and how sure is each claim?

```cypher
// 7 rows
MATCH (m:Model {name: 'Pengi'})-[t:TRAINED_ON]->(s:Split)
RETURN s.name AS split, t.status AS status, t.coverage AS coverage, t.exposure_type AS exposure_type
ORDER BY t.edge_id, split
```

Which clips of other splits come from the same YouTube video as this AudioCaps test clip?

```cypher
// 2 rows: audioset_unbalanced and vggsound_train
MATCH (e:Clip {uid: 'audiocaps_test:-CcGuq0yoKo_30'})-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(t:Clip)
WHERE t <> e
RETURN v.ytid AS video, t.uid AS other_clip, t.split AS other_split
ORDER BY other_clip
```

Which papers say they already removed overlaps, and with what?

```cypher
// 7 rows
MATCH (m:Model)-[x:APPLIED|CLEANED_AGAINST]->(target)
RETURN m.name AS model, type(x) AS edge, target.name AS target
ORDER BY model, target
```

Which splits hold clips cut from Freesound recording 100038? `fsid` is an integer: the same id written as `'100038'`
returns no rows and no error.

```cypher
// 2 rows: esc50 and wavcaps_fs
MATCH (:Recording {fsid: 100038})<-[:CUT_FROM]-(c:Clip)
RETURN c.split AS split, count(c) AS clips
ORDER BY split
```

For a model's full exposure per benchmark, an agent should run `queries/06-model-exposure.cypher` with `$model` set,
or a person `crosstalk model Pengi`. For Pengi on ESC-50 that gives 486 of 2,000 clips through confirmed whole splits
and 1,800 through all stated splits.

## What an answer should say

A count is exposure, not effect. Say a clip "shares a source recording with" or "comes from the same YouTube video
as" a training clip, call a model's count a contamination risk, and give both ends of its range: "confirmed whole splits" and "all
stated splits". `AGENTS.md` has the full
list of words to use and to avoid.
