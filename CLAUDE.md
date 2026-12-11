# CLAUDE.md

Claude Code reads this file. The instructions are the same for every agent, so they live in one place:

@AGENTS.md

`.mcp.json` registers the store as the `crosstalk` MCP server. Approve it when Claude Code asks, then ask questions
about the data; Claude Code calls `read_cypher` and `get_schema` on `data/crosstalk.rl`, read-only.
