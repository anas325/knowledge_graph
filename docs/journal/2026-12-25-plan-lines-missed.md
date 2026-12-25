# Read the plan lines that were missed; Arabic scans read several ways

**Date:** 2026-12-25. **Versions:** `plan-tables-v4`, `plan-items-v7` (before: v2 of both).

**Decision.** Scanned tables are rebuilt from their ruled lines, Arabic cells are read several times, and the line rules
accept tables whose titles were lost. The hand corrections and link decisions now carry the new line numbers.

## What changed

- **Tables** (`tenders/ruled.py`, v3): the page is straightened and rows and columns come from the ruled lines, so a table that
  continues on the next page or has faint lines is no longer dropped.
- **Arabic cells** (`tenders/arabic.py`, v4): Tesseract returned nothing for many clear Arabic cells. Each cell is now read whole, line by
  line and at other sizes. The most confident reading wins; for numbers, the one most readings agree on. Shaded titles are cleaned first.
- **Lines** (`plan_items.py`, v3 to v7): titles on two rows or lost in shading, "Réservé" typed under Observation, a table that
  continues without titles, a row split by a faint line, a year title without its number.
- **Amounts left empty rather than wrong:** a year or a phone number, and a scanned amount with no decimal point when the others in the
  plan have one (32411: `35570148` is 355,701.48).

Only 52 plans were read again for v4. The other 175 have no scanned page in Arabic, so nothing in their reading changes: their v3 pages (620)
were copied as v4.

## Result

| | v2 | v7 |
| --- | --- | --- |
| Planned contracts | 10,074 | 11,006 |
| With an estimate | 3,114 | 3,405 |
| With a month | 7,183 | 7,694 |
| With a place | 8,772 | 9,953 |
| Marked as reserved, or not | 1,910 | 2,251 |
| Pages with a table that gave no line | 35 | 24 |

In silver (10,867 usable lines, 99 unreadable instead of 186):

| Was it in the buyer's plan? | Awards | Open notices |
| --- | --- | --- |
| Clear | 125 (was 115) | 24 (22) |
| Likely | 15 (8) | 2 (2) |
| Not in the plan | 100 (86) | 55 (39) |
| Plan in Arabic, or naming no works | 6 (37) | 16 (34) |

Of the awards whose plan could be compared, 125 of 240 (52%) were clearly in it; 24 of 81 open notices (30%).

## Checks against the pages

- **v3**, 12 unseen plans: 93 of 97 contracts found; on Arabic scans only 7 of 11. That is why Arabic was fixed before going on.
- **v6 rules in progress**, 11 random scanned pages (6 in Arabic, 5 from plans never opened before): 86 of 89 contracts found, 59 of 62 in
  Arabic and 27 of 27 in French. 43 of 48 printed estimates read, the other 5 left empty, none wrong. Two lines had the wrong year and two
  were table titles taken for contracts. Those four and two of the missed contracts were then fixed, so this page set is no longer unseen.
  The Arabic plans had been in the test set for the reading, though these pages had not been looked at.
- All new estimates of 10M MAD or more were listed. That showed a phone number read as 524M MAD on 22 lines and lost decimal points; both fixed.
- Bronze award and notice hashes unchanged, award figures unchanged, two silver builds identical.
- Corrections: 5 of 16 dropped because the page is now read right; the rest and all link decisions renumbered.

## Limits

- The 10 more clear links and 7 more likely ones have not been read by hand. 17 likely links are open.
- 2,490 estimates still rest on one reading of a scan.
- What is still missed: `docs/backlog/plan-reading-errors.md`.
