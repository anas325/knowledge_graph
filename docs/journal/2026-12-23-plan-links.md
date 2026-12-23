# Link planned contracts to notices

**Date:** 2026-12-23. **Commit:** see the commit that adds this file. **Versions:** `plan-items-v2`, rules in
`tenders/plan_links.py`.

**Decision.** Link each stored notice (award result or open consultation) to the planned contract it came from, by rules,
when read, without storing the result. Only plans of the same buyer are compared. Title words decide, rare ones counting
more; then road, kilometres, lot, zone, tranche, province and year must not contradict, and amounts strengthen or weaken
the link. Links are `clear` or `likely`.

**Why.** Questions 24 and 26 of the benchmark compare plans with what was published. The portal gives no identifier
common to a plan and a notice.

**Result** (260 award results and 127 open notices)

| Outcome | Awards | Open | Meaning |
| --- | --- | --- | --- |
| Clear | 63 | 13 | |
| Likely | 19 | 9 | |
| No match | 62 | 52 | The buyer's plan has works, none fits |
| Plan in Arabic | 1 | 12 | Notices are in French; the words cannot be compared |
| Plan names no works | 28 | 5 | All Casablanca Aménagement: its plan holds two service lines |
| No plan | 87 | 36 | We hold no plan for this buyer |

- 104 of 387 notices are linked (27%); 104 of the 218 whose buyer has a readable plan of works (48%).
- They cover 99 planned contracts. 12 of these have several notices: lots, or a tender launched again.
- All 104 links were read by hand, comparing the two texts:

| | Right | Doubtful | Wrong |
| --- | --- | --- | --- |
| Clear (76) | 74 | 2 (1052156, 1072132) | 0 |
| Likely (28) | 22 | 4 (1060477, 1065405, 1067390, 1019357) | 2 (1063361; 1068363, wrong line of the right plan) |

**Fixed on the way.** `plan_places.py` read "Jorf Lasfar" as the commune of Jorf (Drâa-Tafilalet), so contracts there
counted as outside the region. 8 planned contracts changed place, all checked.

**Limits**

- The rules were tuned on these same notices, so the hand check is not a fresh test. Repeat it on the next results.
- **A planned contract without a link is not proof that it was never published.** Results are a sample and go back only
  to May 2026. Questions 24 and 26 still need the full history.
- Known misses: 1070095 (Kridid tracks, 5.18 km against 5.23 planned), 1049321 (Kridid solar panels), 1072692 (Ouled Saleh
  industrial zone, planned as "viabilisation"), 1070121 (Berrechid agriculture office), 1064013 (RN1, planned for 2027 and
  awarded in 2026: later years are excluded because yearly lines repeat the same words).
- Works carried out by another body than the one that planned them are not linked.
- Arabic plans need a French-Arabic word list or a translation step.
