# Read buyers' plans into planned contracts

**Date:** 2026-12-23. **Commit:** first version `b3e8c94`; the rules measured here came after it.
**Versions:** `plan-tables-v2`, `plan-items-v1`.

**Decision.** Turn plan files into one row per planned contract with rules on the column titles, no LLM. When a
title is misread, the column's content decides (amounts, months, procedures).

**Why.** Plans are tables with nearly the same columns everywhere, so rules are free, repeatable and traceable to a
cell. Results history was postponed to do this first.

**Result** (226 of the 227 downloaded plans read, 225 gave contracts)

| Measure | Value |
| --- | --- |
| Planned contracts | 10,074: 7,704 for 2026, 1,254 for 2027, 1,060 for 2028, 45 for 2025, 11 without a year |
| Estimate read, when the plan gives one | 3,114/3,338 (93%) |
| Period read, when the plan gives one | 7,183/7,463 (96%) |
| With a place, as printed | 7,816/10,074 (78%) |
| Tables not recognised | 149/1,710 (9%); those looked at were mostly signature boxes and damaged scans |
| Fresh check: 7 random scanned pages not used to write rules | all 57 amounts read match the page |
| Casablanca-Settat works | 2,305 contracts; 14,236M MAD on the 1,022 with an estimate |
| Of these, planned for December 2026 or later, with a month | 206 contracts; 469M MAD on the 88 with an estimate |

The Grand Stade de Casablanca (plan 33483, lots 3 to 9) is 8,715M of the 14,236M MAD.

**Errors found by checking, now fixed**

- Estimates in millions of dirhams were read 1,000 times too high (plan 32941: "160,000" is 160 million). Found by
  listing the largest amounts, not by the page sample.
- Two plans had 24 contracts under the wrong year, taken from the opening sentence.
- A zip can hold the same plan twice (Word and scan, French and Arabic). The less reliable copy is skipped if it
  shares 60% of the amounts and adds no category. Three plans are affected (32661, 32949, 33848). A first version
  compared amounts only and wrongly dropped two files; both are kept now.

**Limits**

- "Read" means a value was found, not that it is right. The page check covers amounts on 7 pages; it was made before
  the last fixes, which were checked on the plans they concern and by comparing old and new output.
- A plan is an intention. Rows are not linked to the notices or awards that followed.
- Places are not matched to communes. National buyers' rows count as regional when they name a place in the region,
  so homonyms can pass and rows without a place are missed.
- Some tables on skewed phone scans are not found (Ouled Hcine, plan 33335: 10 lines missing). Garbled Arabic objects
  remain on French pages.
- Not read: 33026 (Settat provincial council, old Word format). Read but no contract found: 32158. Not downloaded: 2.
