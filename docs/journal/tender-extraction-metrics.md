# Tender extraction: metrics per version

The table below uses the first sample: 200 award notices from marchespublics.gov.ma (works, Casablanca-Settat), 199 with readable text.
Model: `nvidia/nemotron-3.5-super-vl:free`. Percentages are of notices with at least one awarded lot.

**Read with care.** "Grounded" means the value appears in the notice text, not that it is correct. The place
rules were tuned on this same sample; a check on 60 unseen notices gave 94% (see the end of this page).

## Results

All versions scored on 2026-12-23 with the place rules of commit `94b725d`, so the rows compare directly.

| Version | Extracted | Awarded | Winner | Amount | Winner + amount | + place (gate, needs 80%) | Gate without portal-only places |
| --- | --- | --- | --- | --- | --- | --- | --- |
| award-v4 | 199 | 176 | 140 (80%) | 121 (69%) | 120 (68%) | 109 (62%) | 103 (59%) |
| award-v5 | 199 | 176 | 151 (86%) | 137 (78%) | 135 (77%) | 123 (70%) | 117 (66%) |
| award-v6 | 193 (stopped early) | 156 | 155 (99%) | 150 (96%) | 149 (96%) | 135 (87%) | 125 (80%) |
| award-v7 | 199 | 161 | 160 (99%) | 160 (99%) | 159 (99%) | 144 (89%) | 132 (82%) |
| award-v8 | 199 | 161 | 160 (99%) | 160 (99%) | 159 (99%) | 144 (89%) | 131 (81%) |
| award-v9 | 199 | 161 | 160 (99%) | 160 (99%) | 159 (99%) | 144 (89%) | 132 (82%) |

- v9 is scored with the place rules added with it; v8 gives the same figures under both sets of rules.
- v1 to v3 ran on 2 to 53 notices per model, too few to compare.
- "Awarded" fell from 176 to 161 because 15 notices had no winner after all (mostly `INFRUCTUEUX`).
- v4 to v7 are scored against the current OCR text for place clues, so their gate is slightly generous.

## Gate as reported at the time

The definition changed, so these figures do not compare with each other or with the table above.

| Commit | Version | Gate | Place meant |
| --- | --- | --- | --- |
| `6278fab` | v5 | 44% | seed commune |
| `8f0a957` | v5 | 81/176 (46%) | seed commune |
| `ff4bc19` | v5 | 112/176 (64%) | commune or province |
| `f3d3b8b` | v7 | 125/161 (78%) | commune or province |
| `4629a1f` | v7 | 144/161 (89%) | plus buyer and portal fallbacks |
| `94b725d` | v8 | 144/161 (89%) | same, stricter fuzzy names |

## What each version changed

The version goes up when the prompt, the value checks or the OCR text change.

| Version | Change |
| --- | --- |
| v1 | First prompt: winner, amount, tax, opening date per lot, and the place. Copy exactly, never guess. |
| v2 | Lists the amounts found in the text to pick from; fields required, so the model stops skipping the amount. |
| v3 | 10-notice trial, never committed. Difference not recorded. |
| v4 | Portal's place left out of the prompt; asks for the commune, arrondissement or douar. `NEANT` = no award. |
| v5 | Prompt wording unchanged. Numbers run together by OCR are split; sideways pages turned upright. |
| v6 | Uses `[TABLE ROW]` lines first; rules for failed tenders; minimum amount and other currency fields. |
| v7 | Tax-included amount, min/max as one lot, each lot once; flags amounts the two readings disagree on. |
| v8 | Prompt wording unchanged. Disputed table amounts are read a third time. |
| v9 | Winner copied as printed, "Société" included; the name is cleaned in code. |

## Checked against the scans

- **v7, 26 disputed amounts** (found in only one of the two readings): 24 right, 1 wrong (ALEQ, fixed in v8),
  1 not visible in the crop (1073019).
- **v7, 16 random undisputed amounts:** about 14 could be read, all right.
- **v8, 60 unseen notices, all read by eye:** amounts 54/54 right, winners 51/54 clean, usable winner + amount +
  place 51/54 (94%). See [the check](2026-12-23-check-on-unseen-notices.md).
- **v9, same 60 notices (no longer unseen):** amounts 54/54, winners 54/54 clean, usable 51/54. All 215 awards: gate
  195 (91%), 178 (83%) without portal-only places. See [names as printed](2026-12-23-winner-names-as-printed.md).
- **v9, 131 new notices from 2023 to 2026, never used for tuning:** gate 101/102 (99%), 79 (77%) without portal-only places. 31 compared
  with their scans: amounts 31/31 right, one more amount missed (934469), 3 winner names misread. All 317 awards: gate 296 (93%),
  257 (81%) without portal-only places. See [older awards extracted](2026-12-24-older-awards-extracted.md).
- **v9, all awards on display (1,422 extracted):** gate 1,066/1,191 (90%), 974 (82%) without portal-only places. 24 random new notices
  compared with their scans: **amounts 17/20 right**, winners 18/20. Reversed Arabic numbers and amounts built from dates pass the
  grounding check. See [the full collection](2026-12-25-full-collection-extracted.md).
- **Silver rules over v9 (1,422 extracted):** 991 of 1,263 awarded lots confirmed, 269 single reading, 3 without an amount. 30 random
  amounts confirmed by both readings, compared with their scans: 30/30 right. The 60 hand-read notices: amounts 54/54, winners 54/54. See
  [the silver layer](2026-12-25-silver-awards.md).
- **Plan lines (`plan-items-v2`) in silver:** 54 of 55 scanned estimates of 20M MAD or more right; on 12 random scanned pages all values read were
  right and 88 of 93 lines were read. See [open notices and plans](2026-12-25-silver-open-and-planned.md).
- **Plan lines (`plan-items-v7`, `plan-tables-v4`):** on 11 random scanned pages, checked just before the last fixes, 86 of 89 contracts were found (Arabic 59 of 62)
  and 43 of 48 estimates read, none wrong. 11,006 lines instead of 10,074. See [plan lines that were missed](2026-12-25-plan-lines-missed.md).
- **Plan lines (`plan-items-v8`):** same 11,006 lines and values as v7, except the small-firms mark: 137 more lines read as reserved and 13 as not
  reserved, in 32 plans. Not checked on a random sample of scans. See [three gaps](2026-12-27-graph-gaps.md).
