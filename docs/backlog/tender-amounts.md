# Tender amounts and lots still wrong or unchecked

**Status:** mostly fixed (2026-12-23) by reading tables cell by cell (`tenders/tables.py`) and `award-v9`.
Winner + amount grounded went from 135/176 awarded notices (v5) to 159/161 (v8 and v9).

Still open:

- **Amounts found in only one reading:** 25 of 161 awarded notices carry `amount_readings_agree: false`.
  Checked against the scans: 24 right, one (1073019) not visible in the crop. A disputed cell is now read a
  third time at a smaller size, which fixed the one wrong amount (1016219, ALEQ SA: 53 281 568,94, first
  read as 93 281 568,94). Before the graph load, decide whether flagged amounts get lower confidence.
- **Not usable:** 1047687 (winner misread, no grid found) and 1068273 (amount in euros, kept in
  `amount_other_currency`).
- **Same tender published twice:** 1067229/1067230 (N°9/ASO/2026), 1010842/1010843 (N°16-2026 MOD-SAZ) and
  1012645/1013065 (N°3/DAT/2026). The graph load must merge
  such pairs or the amount counts twice.
- **Same company, different spelling:** "HTCC"/"HTTC", "ZAMANE EL KHEIR"/"ZAMANE EN KHEIR", "CGPC SARL"/"La COMPANIE
  GENERALE DE PAYSAGE ... (CGPC)". Joint winners ("Groupement GTR & GTIC") are still one name. Both belong to company
  matching (milestone 5, step 3).
- **Places less precise than the notice:** 1005681 and 1007564 (El Jadida) and 1006255 (Berrechid) give the
  province, not the town.
- **Unclear outcome:** 1009059 is a cancelled tender that v9 called awarded, with no winner or amount. It counts as
  "unclear"; look at any such notice by hand.
- **Min/max contracts:** `amount_mad` is the maximum and `amount_min_mad` the minimum. Totals should say so.
- **Places (2026-12-23):** the milestone-4 gate is met on the sample: 144/161, or 131/161 without the 13
  places known only from the portal. Those 13 should get lower confidence in the graph. Still at province
  level: Parc des Expositions Mohammed VI (El Jadida); press reports hint at the commune of Haouzia but
  none states it. The 15 without a single place cover several provinces, or a place wider than the portal's.
