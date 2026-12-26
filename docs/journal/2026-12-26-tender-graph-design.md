# How tenders go into the graph

**Date:** 2026-12-26. Decided with the user on a whiteboard, one question at a time. Figures from `silver.*`, `plan-items-v7`, before the last
24 awards were extracted. The loader followed the same day: [Tenders loaded into the graph](2026-12-26-tender-graph-loaded.md).

**Decision.** The shape below is agreed.

```
(:Buyer)-[:ISSUED]->(:Tender)-[:LOCATED_IN]->(:Commune)
(:Company)-[:WON]->(:Lot)-[:PART_OF]->(:Tender)-[:HAS_TYPE]->(:Sector)
(:Tender)-[:PLANNED_AS]->(:Tender)      # a notice -> the planned contract it came from
```

| Question | Decided | Turned down | Why |
| --- | --- | --- | --- |
| Type of works | A `:Sector` node, a fixed list of types, several per tender | A property on the tender | 295 of 1,411 titles fit more than one type |
| Planned contracts | Works in Casablanca-Settat (2,549) plus 20 others linked to a notice: 2,569 | All 11,006 | The first version covers construction in the region |
| Open notice and its result | One tender; its stage changes | Two linked tenders | Same contract, counted once. Uncertain matches stay apart and are listed |
| Lots and joint winners | A `:Lot` node with the amount, also for tenders with one lot | One `WON` per company and lot, with a group number | 97 lots have joint winners. Per company, their 16,284M MAD would add up to 32,908M |
| Amounts read once | Loaded, marked `single_reading` | Confirmed amounts only | 269 of 1,263 awarded lots, 1,178M MAD |
| Updates | The tender part is rebuilt whole from silver | Changing only what is new | Plan line numbers change with the reading rules. News, communes and companies named in news are not touched |

## Consequences

- `Lot` joins the PRD's fixed list of node types.
- The PRD says to close an outdated fact with an end date, not delete it. For tenders that history stays in the raw tables; the graph shows
  the current state.
- First-seen dates come from the raw tables at each rebuild.

## Not checked

- The types themselves were settled the same day: see [Nine types of works](2026-12-26-types-of-works.md).
- Joining an open notice to its result (same buyer, reference and title) rests on one case.
