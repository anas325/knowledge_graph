# Tender amounts and lots still wrong or unchecked

**Status:** mostly fixed (2026-12-23) by reading tables cell by cell (`tenders/tables.py`) and `award-v8`.
Winner + amount grounded went from 135/176 awarded notices (v5) to 159/161 (v8).

Still open:

- **Amounts found in only one reading:** 25 of 161 awarded notices carry `amount_readings_agree: false`.
  Checked against the scans: 24 right, one (1073019) not visible in the crop. A disputed cell is now read a
  third time at a smaller size, which fixed the one wrong amount (1016219, ALEQ SA: 53 281 568,94, first
  read as 93 281 568,94). Before the graph load, decide whether flagged amounts get lower confidence.
- **Not usable:** 1047687 (winner misread, no grid found) and 1068273 (amount in euros, kept in
  `amount_other_currency`).
- **Same tender published twice:** 1067229 and 1067230 are both N°9/ASO/2026. The graph load must merge
  such pairs or the amount counts twice.
- **Min/max contracts:** `amount_mad` is the maximum and `amount_min_mad` the minimum. Totals should say so.
- **Places (2026-12-23):** the milestone-4 gate is met on the sample: 144/161, or 131/161 without the 13
  places known only from the portal. Those 13 should get lower confidence in the graph. Still at province
  level: Parc des Expositions Mohammed VI (El Jadida); press reports hint at the commune of Haouzia but
  none states it. The 14 without a single place cover several provinces, or a place wider than the portal's.
