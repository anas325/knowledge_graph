# Fix three gaps the benchmark showed

**Date:** 2026-12-27. **Versions:** `plan-items-v8` (before: v7).

The [benchmark with Claude subagents](2026-12-27-eval-claude-agents.md) lost points on three things the graph had wrong or missing.

| Gap | Cause | Fix |
| --- | --- | --- |
| RR301: a planned contract of 150M MAD had no award | The plan counts kilometres from another start than the notices, so the rule saw different sections | Four "same" lines in `plan_link_decisions.csv` |
| GTIC and GTIC MAROC were two companies | Short name on one of four awards | One line in `company_aliases.csv` |
| Berrechid: 5 of 15 works reserved for small firms were not marked | "PME" or "Réservé aux PME" typed under "Observation", and a column titled "Entreprises visées", were not read | Rule in `plan_items.py` |

- **RR301:** the four awards run end to end, PK 190+640 to 235+310: 44.7 km and 149.5M MAD, against 45 km and 150M planned, same buyer.
- **Berrechid, read on the scans:** five amounts for Oulad Abbou that OCR had missed, and the Arabic page of the Foqra Oulad Aameur plan, which
  repeated its French page and was counted twice. Both are in `plan_corrections.csv`.

**Measured:** the rule marks 150 more lines in 32 plans (137 reserved, 13 not reserved) and changes no other field. Compared row by row, silver
changed only where intended; the graph matches silver. The 15 Berrechid works of the fact list are all marked, with no extra one.

**Limits**
- "30% réservé aux TPE et PME" is not read as reserved: it can be the buyer's yearly quota.
- 18 plans mention small firms but have no line marked as reserved. They were not opened one by one.
- The benchmark was not run again. These fixes were made from its questions, so a better score on them would not show that other questions improve.
