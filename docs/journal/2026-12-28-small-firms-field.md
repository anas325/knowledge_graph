# Read the portal's small-firms field

**Date:** 2026-12-28. **Commit:** the one that adds this entry.

**Decision.** The consultation page's yes/no field "Réservé à la TPE et PME..." is parsed (`tenders/parser.small_firms`) into
`silver.open_notices.small_firms` and `:Tender.small_firms`, the name planned contracts already use.
**Why.** Benchmark question 13 could be answered for planned contracts only.
**Result.** Of 146 open-consultation records: 23 yes, 108 no, 15 not stated. Among those still open: 11 yes, 70 no, 10 not stated.
**Limits.** Result notices show the field blank (all 1,463 stored pages), so a result has a value only when we had collected its
call for bids: 2 so far. The parsed values were not compared with the live portal by eye.
