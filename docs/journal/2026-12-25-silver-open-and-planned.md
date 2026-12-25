# Open notices and plans in silver, linked to awards

**Date:** 2026-12-25. Figures are for `plan-items-v2`; newer ones in [the plan lines that were missed](2026-12-25-plan-lines-missed.md).

**Decision.** Silver now also holds open notices, buyers' plans and planned contracts, with one shared list of buyers. For every award and
open notice it records whether the works were in the buyer's plan. One command, `silver.build`, replaces `silver.awards` and rebuilds
everything together. Plans from before 2026 stay in the backlog (`docs/backlog/older-plans.md`).

## What was wrong in the tables

| Gap | What silver does |
| --- | --- |
| Studies, checks and purchases listed under works | Category from the line's own words (315 lines) |
| Dates read as amounts (69), reversed Arabic amounts, lots not added up | Rejected, reordered or summed |
| Year contradicted by the line's own date (64) | The date wins |
| OCR noise (186 lines) and lines naming nothing (37) | Kept, marked in `issue`, left out of counts |
| Rows cut by a page break (4); contracts listed twice (10), eight of them in both the medical faculty's and its university's plan | Joined or marked by hand, 57M MAD no longer counted twice |
| Bid-opening dates later than publication, or years before it | Dropped |

## Link rules changed

- A notice is compared only with lines planned for its year or earlier. All five links to older awards were false and are gone.
- Links are confirmed by reading: all 111 links the rules called clear, 36 likely ones and 22 near misses were read. Three clear ones were false
  (977014, 1032308; 1043032, now on its right line). 28 pairs were set as the same and 6 as different in `seed/plan_link_decisions.csv`.

## Result

| Was it in the buyer's plan? | Awards | Open notices |
| --- | --- | --- |
| Clear | 115 | 22 |
| Likely | 8 | 2 |
| Not in the plan | 86 | 39 |
| Plan in Arabic, or naming no works | 37 | 34 |
| Only plans for later years | 686 | 0 |
| No plan held | 479 | 42 |

- Where the plan could be compared, 115 of 209 awards (55%) and 22 of 63 open notices (35%) were clearly in it.
- Works planned for 2026 in the region: 1,606, 15,300M MAD where estimated. 1,492 of them, 5,771M MAD, have no notice in our data. They may
  still have been published: our results are a sample.
- 68 awards with one planned line and both amounts: the award is 1.02 times the plan's estimate at the median, and between 0.93 and
  1.22 for the middle 80%.
- Open: 122 notices, 3,464M MAD.

## Checks

- Bronze hashes unchanged; award figures unchanged; two runs identical; every plan line and open notice appears once.
- All 55 scanned estimates of 20M MAD or more, compared with the page: 54 right. 33023 line 5 was read ten times too large.
- 12 random scanned pages: every estimate, year and category read was right, but 5 of 93 printed lines were missing.

## Limits

- "Not in the plan" can mean a line missed by OCR, or a plan changed since.
- 2,169 estimates rest on one reading of a scan.
- 10 likely links are open: the titles are too general or the amounts too far apart to decide.
