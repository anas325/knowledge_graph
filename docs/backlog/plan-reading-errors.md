# Errors in reading buyers' plans

**Status:** partly corrected in silver on 2026-12-25; the reading itself (bronze) is unchanged (found 2026-12-23 while answering the "Now" questions, `docs/benchmark/answers-2026-12-23.md`).
All are in `plan-tables-v2` / `plan-items-v2`.

- **Studies and quality control counted as works** (*corrected in silver, `category_rule = own_words`*)**:** 146 of the 2,445 works in the region, by title words ("Contrôle de
  qualité des travaux...", "إنجاز دراسة"). Either the plan lists them with its works (32941) or the services heading was
  missed (32464, page 4). Totals of works include them.
- **"No" read as "9":** the Arabic لا in the small-firms column of plan 32464, five lines.
- **Lines or amounts missed on scans:** 32941 page 2, RP 3471, 5.0M; 32464 page 1, five estimates and the small-firms
  flag of the covered market; 32464 page 4, at least one line; 33165 #22, 1.0M.
- **Later years missing:** 32556 (Oulad Azzouz) has tables for 2027 and 2028, but only its 25 lines for 2026 were read.
- **Rows lost under a page break or in a table without titles:** on 12 random scanned pages, 88 of 93 printed lines were read; four of the
  five missing are on 33204 page 2, where the table continues from page 1. 35 pages in 22 plans have a table and gave no line at all
  (`silver.plans.pages_unread`), for example 32661 (9 pages), 32736 page 2 and 32730 pages 2 and 4. Fixing this comes first: a missed
  line makes a planned contract look unplanned.
- **Arabic plans:** 32 notices could not be compared because the plan is in Arabic and the notice in French. Needs a translation step.
- **33510 (regional utility):** poor scan, 12 unreliable lines, and the main buyer of water works.
- **Title cut to the buyer's name, then linked as "clear":** 32959 line 13 reads only "hospitalo-universitaire ibn rochd casablanca", so
  `plan_links.py` matched it to award 1032308 (waterproofing). *Corrected in silver:* it is the end of line 12, cut by the page break
  (`joins` in `seed/plan_corrections.csv`). Three more such rows were found and joined.
