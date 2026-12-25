# Tender amounts and lots still wrong or unchecked

**Status:** mostly fixed (2026-12-23) by reading tables cell by cell (`tenders/tables.py`) and `award-v9`.
Winner + amount grounded went from 135/176 awarded notices (v5) to 159/161 (v8 and v9).

Since 2026-12-25 the `silver` tables correct or flag these and merge repeat publications
(`docs/journal/2026-12-25-silver-awards.md`).

Still open:

- **Single readings:** 268 lots below 20 million MAD rest on one OCR reading and are not checked by eye.
- **Four lots to settle:** 931509 (unclear digits on the notice itself), 970702 (two publications disagree), 745968 and 1068273
  (other currency).
- **Winners in swapped table rows:** 893563 was found only through its large amounts; others may exist.
- **Not extracted:** `.doc` files, and 832916 (the model fails every time; scan: SIVAR, 491,190.00 MAD).
- **Amounts found in only one reading:** 25 of 161 awarded notices carry `amount_readings_agree: false`.
  Checked against the scans: 24 right, one (1073019) not visible in the crop. A disputed cell is now read a
  third time at a smaller size, which fixed the one wrong amount (1016219, ALEQ SA: 53 281 568,94, first
  read as 93 281 568,94).
- **Not usable:** 1047687 (winner misread, no grid found) and 1068273 (amount in euros, kept in
  `amount_other_currency`).
- **Same tender under two references:** 1067229/1067230 (N°9 and N°10/ASO/2026, same winner and amount) stay two tenders, because
  the reference differs. Other repeat publications are merged.
- **Same company, different spelling:** see `company-look-alikes.md`. "HTCC"/"HTTC" is too short for the look-alike list.
- **Places less precise than the notice:** 1005681 and 1007564 (El Jadida) and 1006255 (Berrechid) give the
  province, not the town.
- **Unclear outcome:** 1009059 is a cancelled tender that v9 called awarded, with no winner or amount. It counts as
  "unclear"; look at any such notice by hand.
- **Min/max contracts:** `amount_mad` is the maximum and `amount_min_mad` the minimum. Totals should say so.
- **Places (2026-12-23):** the milestone-4 gate is met on the sample: 144/161, or 131/161 without the 13
  places known only from the portal. Those 13 should get lower confidence in the graph. Still at province
  level: Parc des Expositions Mohammed VI (El Jadida); press reports hint at the commune of Haouzia but
  none states it. The 15 without a single place cover several provinces, or a place wider than the portal's.
