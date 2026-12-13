# AI use

This file records where AI tools were used to make Crosstalk, and what checks the result. Commits and pull requests
carry no AI attribution lines, so this file is the record.

## Making it

Two people built Crosstalk in two lanes, each editing only its own files. The plan also gave a third lane to an AI
agent.

- **Lane B, the teammate.** Claude Code, Anthropic's coding agent, with Claude Opus 5.5, wrote most of lane B's code,
  tests and documentation from the plan's task list: the YouTube adapters (B1, B2), the model table (B3), the
  surfaces on the fixture (B4), the CLI and `crosstalk serve` (B5), the model recount (B6), `audit` and `explain`
  (B7), the demo page and its export (B8), the model view and `crosstalk model` (B9), the agent files and the Neo4j
  Browser guide (B10), and this file (B11). The teammate chose each task, read the changes, ran the tests and opened
  each pull request.
- **Lane A, the owner.** To be completed by the owner before this file merges: the tools lane A used, and for which
  parts.
- **Lane C, an AI agent.** The plan gave lane C to a GPT agent that the owner ran in its own worktree, for a
  read-only review of merged pull requests and for tasks that each had a fallback in lane A (A9, A15, A16). The owner
  reviewed each of its pull requests. To be completed by the owner before this file merges: which tasks lane C
  landed, and the agent and model it ran.

The owner reviewed and merged every pull request into `main`. No agent merged anything.

## What checks the work

The numbers do not rest on any AI tool's word:

- Every rebuild compares Relate's counts with a separate recount in plain Python (`oracle/`), and stops if they
  differ.
- `crosstalk check` compares the store with 15 numbers that papers and dataset authors published, and with the two
  tier 2 counts. It prints one PASS or FAIL line for each.
- A FAIL line is treated as a defect in the code or the data. No check or test was loosened to make it pass.
- `models/models.csv` quotes each paper's own sentence with the address it came from, so each training claim and
  reported number can be checked against the paper.

## Inside Crosstalk

- Crosstalk runs no AI model. Every count comes from a Cypher query on the store, checked against the recount.
- `AGENTS.md`, `CLAUDE.md` and `.mcp.json` let an AI agent query the store read-only over MCP. Nothing needs them.
  The README records the test: on 11 December 2026, Claude Code 2.1.341 with Claude Fable 5.2 answered the five
  questions in `docs/agents.md`, and all five answers matched.
- One dataset was made with AI help: WavCaps's authors used ChatGPT to turn the source descriptions into captions.
  Crosstalk reads no caption from it. It reads recording IDs, video IDs and start seconds, and turns the author field
  into uploader keys.
