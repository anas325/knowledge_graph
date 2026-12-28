# Tenders linked to major projects

**Date:** 2026-12-28. **Commit:** not recorded.

**Decision.** Silver now stores which listed project each award, open notice and planned contract belongs to, with the evidence
(`silver/project_match.py`), and the graph has `:Project` nodes. In order: a decision by hand, the words of the title, a clear plan link, the
project column of the plan. The last two are `likely`. A project can sit inside another (three stations in the high-speed line) and a tender can
have several. Only the listed projects for now; deciding every big tender comes after.

**Why.** Titles alone missed small changes of wording: "zone logistique de Oulad Saleh" (30M MAD), two bridges of the RN1, the car parks of the Dar
Bouazza corniche. How many were missed had never been measured.

**Result.** 927 titles labelled by hand, 9 of them unclear and left out: 240 links right, 0 wrong, 0 missed (gate: 98% right, 95% found).
Of these links, 117 are on tenders of 20M MAD or more. By evidence: title 216, plan project column 19,
plan link 5. The links cover 22.3 of the 30.0 billion MAD awarded; the total itself did not change.

**How far to trust it.** 673 titles were labelled before the patterns were rewritten, but the patterns were then written with those labels in
view, so 100% is not what new titles will give. The only later test is 250 titles without a link, drawn at random and read afterwards: no clear miss, one unclear.
It says little about wrong links, as only 2 links were outside the first labels. The graph therefore carries 0.99 (clear) and 0.88 (likely), the
lowest shares that would still give no error in 1 case out of 20. After reading the
whole plan `g3h:32315`, one label was corrected (line 23, Al Manbaa) and three were marked unclear (lines 24 to 26).

**Limits.** One reader (Claude), titles only. The unclear titles are in `docs/backlog/big-tenders-without-project.md`. A new lot whose
title does not name its project is missed unless its plan does; `silver.build --review` lists titles that come close (30 today).
