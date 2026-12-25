# Extract every award on display: 1,422 of 1,462

**Date:** 2026-12-25. **Version:** award-v9, prompt unchanged; answers now capped at 4,000 tokens. **Commit:** see the commit that adds this file.

**Decision.** Keep the results, but do not sum or load amounts until the errors below are fixed: passing the grounding check is
not enough on this wider set.

**Result.** All 1,462 awards on display are stored. 1,422 are extracted, 24 wait for the next daily limit, 16 have no readable
text (nearly all old Word `.doc` files).

| | Awards |
| --- | ---: |
| With a winner | 1,191 |
| Winner grounded | 1,187 |
| Amount grounded | 1,169 (98%) |
| **Winner, amount and place (gate, >= 80%)** | **1,066 (90%)** |
| Same, without portal-only places | 974 (82%) |
| Amount found in only one reading | 190 (16%) |

The 60 hand-read notices are unchanged: amounts 54/54, winners 54/54, places 50/54, usable 51/54.

**Compared with the scans, 24 random new one-page notices** (19 awarded, 20 lots):

- Amounts 17/20 right. Wrong: 721703, 782811, 966414. Only 966414 was flagged as not grounded.
- Winners 18/20 right. 966414 is cut off ("SOCIETE DE TRA"), 1058361 has a stray "2".
- The 5 unsuccessful tenders are all right.

**Why amounts pass the check and are still wrong**

| Cause | Awards | Example |
| --- | --- | --- |
| Arabic notice: OCR writes the digit groups in reverse | 721703, 813067, 813081, 970058, 993569 (all 5 found) | 10 988 856,00 read as `856,00 988 10`, stored as 8,560,098,810 |
| OCR missed the amount; one was built from the date and hour | 782811, 953291 | `2024 10:00` stored as 202,410; the scan says 448,320.00 |
| OCR lost or garbled digits | 952743, 906551, 923685, 832826, 967464 | 1.281.768,00 stored as 1,281 |

990619 and 764564 are wrong too, but the check flagged them. Read on the scans: 721703, 782811, 966414, 952743, 970058, 906551,
923685, 832826, 967464, 990619, 764564. The other four are judged from the OCR text. The three biggest false amounts add over 13 billion MAD.
The third group was found among the largest and smallest amounts only, so mid-sized errors of that kind are not counted.

**Runaway answers.** On some notices the model never stops writing: 857457 blocked the queue for 25 minutes, up to 131,072
tokens, and `request_timeout` did not trigger. `max_tokens: 4000` makes such an answer fail in about 40 seconds. 857457 went
through on its third try; 832916 has failed each time (scan: SIVAR, 491,190.00 MAD).

**Limits.** 24 notices is a small sample, one-page PDFs only.
