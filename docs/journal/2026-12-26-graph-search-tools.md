# Graph search tools, first part of the MCP server

**Date:** 2026-12-26. **Commit:** not recorded.

**Decision.** A local read-only MCP server (`Pipelines/agent_tools`, started from `.mcp.json`) with four tools: `find_entity`, `explore`,
`find_connections` and `query_graph` (free read-only Cypher). The agent may add up amounts in Cypher, with rules, until a SQL tool exists; the
PRD wanted totals in SQL only. Every call is logged with its full result in `Pipelines/logs/mcp_calls.jsonl`, for the evals.

**Why.** Guided tools make the common steps safe; Cypher keeps rankings and questions with several conditions possible. The evals will show
which tools earn their place.

**Found on the way**

- FalkorDB silently returns nothing for `MATCH (place) MATCH (t)-...-[:PART_OF*0..4]->(place)`: 0 tenders for Casablanca instead of 1,169.
  `WITH place` between the two fixes it. The agent is told, and `query_graph` adds a warning.
- A pattern can walk back over the same relation, so a company came out as its own joint partner.
- Read-only mode does not refuse `LOAD CSV`. The server does.
- Paths through places and types of works mean little (314 between two companies, 96 without them), so they are left out unless asked for.

**Result.** `uv run python -m agent_tools.check` passes: answers to questions 17, 18 and 21 equal silver, and names, refusals, limits, log and
start-up work.

**After the first real use (same day, from the call log).** A result cut without enough warning cost one answer eight road
contracts. A cut result now starts with `INCOMPLETE` and names the places left out. `query_graph` runs a query that can lose rows a second time
with `WITH *` added and returns the full rows, so the warning no longer appears when nothing was lost. Rows without a `source` are pointed out.
Facts for 10 questions, taken from the documents and the press, are in [fact-lists-2026-12-26.md](../benchmark/fact-lists-2026-12-26.md).

**Limits.** The Cypher in the check was written by hand. Sums made by the agent are not checked. A call during
the daily rebuild can see an incomplete graph. No winner is linked to news yet.

**To do once the tool set settles:** the PRD's tool table, the data dictionary (call log) and `CLAUDE.md`.
