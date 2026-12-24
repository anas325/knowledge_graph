# Errors in reading buyers' plans

**Status:** not started (found 2026-12-23 while answering the "Now" questions, `docs/benchmark/answers-2026-12-23.md`).
All are in `plan-tables-v2` / `plan-items-v2`.

- **Studies and quality control counted as works:** 146 of the 2,445 works in the region, by title words ("Contrôle de
  qualité des travaux...", "إنجاز دراسة"). Either the plan lists them with its works (32941) or the services heading was
  missed (32464, page 4). Totals of works include them.
- **"No" read as "9":** the Arabic لا in the small-firms column of plan 32464, five lines.
- **Lines or amounts missed on scans:** 32941 page 2, RP 3471, 5.0M; 32464 page 1, five estimates and the small-firms
  flag of the covered market; 32464 page 4, at least one line; 33165 #22, 1.0M.
- **Later years not recognised:** 32556 (Oulad Azzouz) has "سنة 2027" and "سنة 2028" headings, but none of its lines
  carry those years.
- **33510 (regional utility):** poor scan, 12 unreliable lines, and the main buyer of water works.
- **Title cut to the buyer's name, then linked as "clear":** 32959 line 13 reads only "hospitalo-universitaire ibn rochd casablanca", so
  `plan_links.py` matched it to award 1032308 (waterproofing). A plan line holding only the buyer's name should not count as a match.
  Found 2026-12-24.
