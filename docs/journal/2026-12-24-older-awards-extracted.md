# Extract the 133 awards found under older place codes

**Date:** 2026-12-24. **Version:** award-v9, unchanged. **Commit:** see the commit that adds this file.

**Decision.** Keep award-v9 as it is: it holds on notices it was never tuned on, going back to 2023.

**Result.** 131 of the 133 were read by OCR and extracted, none failed. The other two are old Word `.doc` files (860735, 804506),
which the reader skips.

| | New (131) | Earlier (259) | All (390) |
| --- | ---: | ---: | ---: |
| With a winner | 102 | 215 | 317 |
| Winner grounded | 102 | 214 | 316 |
| Amount grounded | 101 | 214 | 315 |
| **Winner, amount and place (gate)** | **101 (99%)** | **195 (91%)** | **296 (93%)** |
| Same, without portal-only places | 79 (77%) | 178 (83%) | 257 (81%) |
| Amount found in only one reading | 15 | 33 | 48 (15%) |

- **Compared with the scans, 31 notices:** all 15 whose amount readings disagree, 15 random ones and the one with no amount. All 31
  amounts extracted are right.
- **Missed:** 934469 has no amount; the scan shows 1,729,560.00 MAD. It buys two rubbish trucks, filed under works.
- **No winner:** the 16 notices without an amount in their text all came out as unsuccessful, nothing invented.
- **Winner names:** 3 of those 31 are misread: "NOUAIJA" for NOUAJA (1066774), "GROUPEM ENT" (1019367), "MMOUM SERVICE" for SERVICES
  (779530). At least 7 of the 102 carry the company's town as printed ("NANOTRA - Ouarzazate"), which company matching must remove.

**Plan links.** 119 of 532 notices are now linked to a planned contract, 15 more than before. Read by hand, 13 of the 15 are right, 1 is
doubtful (1044310) and 1 is wrong (1032308, see `docs/backlog/plan-reading-errors.md`).

**Limits**

- The new notices come from fewer buyers with repeated layouts, which may explain the higher gate. Their places rest more often on the
  portal alone.
- Two hospital notices (856761, 856256) also give a maintenance amount, which is not kept.
- The free model stopped at its limit of 1,000 requests a day, which resets at 00:00 UTC; the last 41 ran after that.
