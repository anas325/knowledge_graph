# Journal

What was decided, what changed and what it measured. One file per entry, named `YYYY-MM-DD-topic.md`.
Open work goes in `docs/backlog/`; when an item is done, its outcome belongs here.

**Add an entry when** a decision shapes later work, a prompt, OCR or matching version changes, a gate is
measured, or an approach is tried and dropped. Small fixes stay in the commit message.

**Rules**

- Entries are history: don't rewrite an old one. If a decision is reversed, add a new entry and put
  "Replaced by ..." at the top of the old one.
- Give numbers as counts and percentages, with the sample and version they come from.
- Say what was not checked. Write "not recorded" rather than guess a reason.
- Results per extraction version go in [tender-extraction-metrics.md](tender-extraction-metrics.md), the one
  file that is updated in place.

**Template**

```markdown
# Title

**Date:** YYYY-MM-DD. **Commit:** `hash`.

**Decision.** What we do now.
**Why.** The problem or evidence.
**Result.** What was measured, before and after.
**Limits.** What is unproven, or was rejected and why.
```

## Entries

| Date | Entry |
| --- | --- |
| updated | [Tender extraction: metrics per version](tender-extraction-metrics.md) |
| 2026-12-31 | [Every big tender has a project or none](2026-12-31-big-tenders-projects.md) |
| 2026-12-31 | [30 more bid openings, and shorter waits after a drop](2026-12-31-openings-backoff.md) |
| 2026-12-31 | [Bids in the graph](2026-12-31-bids-in-graph.md) |
| 2026-12-31 | [Bid openings in silver](2026-12-31-bid-openings-in-silver.md) |
| 2026-12-30 | [Read bidders and prices from the bid-opening extracts: first test](2026-12-30-bid-opening-extraction.md) |
| 2026-12-30 | [Collect the extracts of bid-opening minutes](2026-12-30-bid-openings.md) |
| 2026-12-30 | [The LLM step for project links is taken out: a second prompt is better, still mostly wrong](2026-12-30-project-judge-prompt-v2.md) |
| 2026-12-29 | [Project links on a fourth unseen batch: the gate fails again](2026-12-29-project-retest-batch4.md) |
| 2026-12-29 | [An LLM finds project links but cannot be trusted to make them](2026-12-29-project-llm-judge.md) |
| 2026-12-29 | [A review list for tenders near a major project](2026-12-29-project-review-list.md) |
| 2026-12-29 | [Project match words on a portal batch: the gate fails again](2026-12-29-project-words-portal.md) |
| 2026-12-29 | [Match words of major projects fixed; first retest](2026-12-29-project-words-retest.md) |
| 2026-12-28 | [Project links on tenders never seen before: the gate fails](2026-12-28-project-links-unseen.md) |
| 2026-12-28 | [Tenders linked to major projects](2026-12-28-project-links.md) |
| 2026-12-28 | [A list of major projects, entered by hand](2026-12-28-major-projects-list.md) |
| 2026-12-28 | [The other 20 benchmark questions, web only, against the graph](2026-12-28-eval-web-20.md) |
| 2026-12-28 | [The other 20 benchmark questions, graph only](2026-12-28-eval-graph-20.md) |
| 2026-12-28 | [Read the portal's small-firms field](2026-12-28-small-firms-field.md) |
| 2026-12-27 | [Fix three gaps the benchmark showed](2026-12-27-graph-gaps.md) |
| 2026-12-27 | [The benchmark questions answered by Claude subagents](2026-12-27-eval-claude-agents.md) |
| 2026-12-27 | [A basic eval harness, and the first run](2026-12-27-eval-harness.md) |
| 2026-12-26 | [Keep every version of a buyer's plan](2026-12-26-plan-versions.md) |
| 2026-12-26 | [Province and region become nodes](2026-12-26-province-region-nodes.md) |
| 2026-12-26 | [A daily run for tenders](2026-12-26-daily-run.md) |
| 2026-12-26 | [Tenders loaded into the graph](2026-12-26-tender-graph-loaded.md) |
| 2026-12-26 | [Nine types of works, from the words of the title](2026-12-26-types-of-works.md) |
| 2026-12-26 | [How tenders go into the graph](2026-12-26-tender-graph-design.md) |
| 2026-12-25 | [Read the plan lines that were missed](2026-12-25-plan-lines-missed.md) |
| 2026-12-25 | [Open notices and plans in silver, linked to awards](2026-12-25-silver-open-and-planned.md) |
| 2026-12-25 | [A silver layer for awards; Python now, dbt for gold](2026-12-25-silver-awards.md) |
| 2026-12-25 | [Every award on display extracted; amounts need fixing](2026-12-25-full-collection-extracted.md) |
| 2026-12-24 | [Extract the 133 awards found under older place codes](2026-12-24-older-awards-extracted.md) |
| 2026-12-23 | [Search the portal's older place codes too](2026-12-23-older-place-codes.md) |
| 2026-12-23 | [Compare nine answers with web search](2026-12-23-web-comparison.md) |
| 2026-12-23 | [Link planned contracts to notices](2026-12-23-plan-links.md) |
| 2026-12-23 | [Match planned contracts to communes](2026-12-23-plan-places.md) |
| 2026-12-23 | [Read buyers' plans into planned contracts](2026-12-23-planned-contracts.md) |
| 2026-12-23 | [Collect open notices and buyers' plans](2026-12-23-open-notices-and-plans.md) |
| 2026-12-23 | [Keep winner names as printed](2026-12-23-winner-names-as-printed.md) |
| 2026-12-23 | [Check on 60 unseen notices](2026-12-23-check-on-unseen-notices.md) |
| 2026-12-23 | [Read disputed amounts a third time](2026-12-23-third-reading-of-amounts.md) |
| 2026-12-23 | [Where a tender's place comes from](2026-12-23-place-fallbacks.md) |
| 2026-12-23 | [Read tables cell by cell](2026-12-23-tables-cell-by-cell.md) |
| 2026-12-23 | [A province counts as a place in the gate](2026-12-23-province-counts-as-place.md) |
| 2026-12-22 | [HCP 2024 communes as the place seed](2026-12-22-hcp-commune-seed.md) |
| 2026-12-22 | [Keep the portal's place out of the prompt](2026-12-22-portal-place-out-of-prompt.md) |
| 2026-12-22 | [Use a free hosted model for extraction](2026-12-22-hosted-llm.md) |
| 2026-12-20 | [FalkorDB for the graph, PostgreSQL for raw data](2026-12-20-storage.md) |
