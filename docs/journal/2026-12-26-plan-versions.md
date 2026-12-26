# Keep every version of a buyer's plan

**Date:** 2026-12-26. **Commit:** not recorded. Asked for by the user ("we should keep the changed plans (a kind of SCD)"); how to treat
lines a new file does not repeat was also the user's choice.

**Decision.** Plans become a slowly changing dimension (type 2): nothing is overwritten, and each line has the dates it was in force.

- **Raw:** a changed plan is a new file with a new number, and the portal takes the old one off its list. Both files were already kept. New:
  `tender_plans_seen` records when each plan was listed, so we know which one left.
- **Silver** (`silver/plan_versions.py`): a file replaces the buyer's file of the same year that left the list before it appeared. Lines are
  paired one to one by their words. A paired old line ends as `updated` and points to the newer line, which says what changed.
- **Lines the new file does not repeat:** if it repeats at least half of the old lines it is the whole plan, and they end as `dropped`.
  Otherwise it only adds or changes, and they stay in force.
- **Next year's plan** takes over the later years of this year's plan by the same rule; this year's lines are not touched.
- **Links** to notices, and decisions made by hand, follow a line to its newest version. The graph holds the lines in force, plus older ones
  with a notice (`in_force: false`).

Count planned contracts with `issue IS NULL AND valid_to IS NULL`.

**Why.** Silver would have counted the old and the new file together. In three days, 2 of 1,572 plans on the national list were replaced
(Marrakech justice, Rabat utility), both outside our region. No plan changed under the same number. Amendments come in both kinds: the
water office's V3 has 1,735 lines, Settat's amendment no. 24 has one.

**Result**

- Today: no plan of the region has been replaced yet, so totals and links are the same as before.
- Test on 185 stored plans with invented changes (10% of lines removed, 10% new estimate, 10% a misprint, 3 lines added; 7,201 lines): every
  file was judged correctly as whole or partial, no repeated line was missed, and one was paired with a different contract (computer and
  office equipment, in Arabic).
- End to end, rolled back afterwards: two real plans replaced by a copy with lines missing. No notice lost its link.

**Limits**

- Not yet seen on a real replacement in the region. The test also helped set the misprint rule, so it is not independent.
- A second scan of the same plan may differ more than the invented misprints; a line read too differently counts as dropped plus new, and
  `changes` can show an OCR difference. `silver.build --review` lists every replacement.
- A plan replaced twice between two daily runs, or before we could download it, is lost. When the newer file cannot be downloaded, the old
  lines stay in force and the review says so.
- A plan that leaves the list with nothing in its place stays in force (`listed` is false).
- Values corrected by hand in `seed/plan_corrections.csv` stay with the file they were read in.
