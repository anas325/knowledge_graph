# Tender amounts and lots still wrong or unchecked

**Status:** mostly fixed (2026-12-23) by reading tables cell by cell (`tenders/tables.py`) and `award-v7`.
Winner + amount grounded went from 135/176 awarded notices (v5) to 159/161 (v7).

Still open:

- **One misread digit counted as good:** portal ref 1016219 (ALEQ SA) is 53 281 568,94; the cell was read
  as 93 281 568,94. The whole-page text had it right, so it carries `amount_readings_agree: false`.
  26 of 161 awarded notices have that flag. Checked against the scans: 24 right, this one wrong, one
  (1073019) not visible in the crop. Before the graph load, decide whether flagged amounts need a third
  reading or a manual check.
- **Not usable:** 1047687 (winner misread, no grid found) and 1068273 (amount in euros, kept in
  `amount_other_currency`).
- **Same tender published twice:** 1067229 and 1067230 are both N°9/ASO/2026. The graph load must merge
  such pairs or the amount counts twice.
- **Min/max contracts:** `amount_mad` is the maximum and `amount_min_mad` the minimum. Totals should say so.
