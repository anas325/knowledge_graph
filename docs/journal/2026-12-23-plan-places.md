# Match planned contracts to communes

**Date:** 2026-12-23. **Commit:** see the commit that adds this file. **Versions:** `plan-items-v2`, matching rules in `tenders/plan_places.py`.

**Decision.** Link each planned contract to a seed commune or province by rules, when read, without storing the result.
The buyer comes first: a commune buys for its own territory, whatever the place cell says. Next come the place cell, the
project, the object, the known sites, and last the buyer's own province.

**Why.** Many place cells say "Siège" or "Magasin général", but the buyer is often a commune. National buyers
name places all over Morocco, so for them a name shared by communes of different provinces is not guessed.

**Result**

| Measure | Value |
| --- | --- |
| All 10,074 contracts | 4,483 commune, 1,738 province, 473 region, 115 several places, 1,984 outside the region, 1,281 no place (national buyers) |
| Buyers | all 224 read by hand: commune or area right after fixes |
| Fresh sample: 60 random rows whose buyer is not a commune | 59 agree with the row's text; 1 is a garbled scan |
| Casablanca-Settat works | 2,443: 1,690 in a commune, 587 in a province, 166 wider |
| Works still ahead (December 2026 or later, with a month) | 244; 469M MAD on the 88 with an estimate |
| Open notices, 112 still open | 81 commune (was 72), 17 province (24), 14 none (16) |
| Award gate, 215 awards | unchanged: 195 (91%), 178 without portal-only places |

- Open notices now also use the title when it says "à X", "commune de X", "ville de X" or "centre X" for one town.
- Added known sites, with sources: Mohammed V airport (Nouaceur), port of Jorf Lasfar (Moulay Abdellah).

**Contact details removed.** In v1, one ONEE plan (32629) had 294 rows whose `section` held text from the contact
column: names, phones and emails of staff. v2 never keeps them, and reads that plan's "Direction" column as the place.
Estimates and periods are the same as in v1. The v1 rows were deleted on 2026-12-23.

**Limits**

- The sample was judged against the row's own text, not against an outside source.
- "Province" can mean the province's main town: "El Jadida" alone is not taken for the city.
- 871 rows rest only on the buyer's area, the weakest evidence.
- Misspelled places are matched only for the spellings listed in the code. The regional utility's plan (33510) is a poor
  scan and its rows are unreliable.
- The arrondissement of the port of Casablanca is not settled; it counts as Casablanca.
