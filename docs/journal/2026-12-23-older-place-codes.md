# Search the portal's older place codes too

**Date:** 2026-12-23. **Commit:** see the commit that adds this file.

**Decision.** Search with nine older place codes besides the nine current ones (`config/tenders.yaml`). When a card is read, an older
label is given its current name (`tenders/parser.py`): "Province de Berrechid" becomes BERRECHID. The stored page is unchanged.

**Why.** Some buyers still file under older labels, which the current codes do not return and the portal's place selector no longer lists.
The gap showed when open tenders seen on a public aggregator were missing from ours.

**Result**

| Region, works | Current codes | Older codes | Together |
| --- | ---: | ---: | ---: |
| Open consultations listed | 128 | 11 | 139 |
| Award results on display | 1,328 | 133 (9%) | 1,461 |

All 11 hidden notices are now listed; the nine still open were matched to their commune. The new labels change none of the 387 cards
stored before.

**Rejected.** Searching the whole country and keeping our provinces: about 3 minutes for open notices, but an estimated 47 for the
14,163 award results.

**Limits.** The codes were found by trying numbers, and a code shows its label only when a notice uses it. None was seen for
Nouaceur or Médiouna, so theirs, if any, are unknown. A nationwide search of open notices the same day found no other label of
the region. The 133 older awards are not collected yet; the 260 stored are all from the current codes.
