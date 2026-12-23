# Check on 60 unseen notices

**Date:** 2026-12-23. **Version:** award-v8, code frozen at `9879056`.

**Decision.** Milestone 4 passes; stop tuning extraction. What is left goes to `docs/backlog/tender-amounts.md`.

**Why.** The rules had been written while looking at the first 200 notices, so their 89% could not show how new
notices would do.

**Method.** The next 60 notices from the portal, run once with no code change. Claude read winner, amount and
place from each scan before any extracted value existed, then compared. The readings are in
[2026-12-23-unseen-notices-readings.csv](2026-12-23-unseen-notices-readings.csv), usable to test later versions.

**Result.** 54 awards, 6 failed or cancelled tenders.

| Check | Result |
| --- | --- |
| Award or no award | 60/60 right |
| Amount | 54/54 right, including a 4-lot notice and a min/max contract |
| Winner | 51/54 clean; the right company in all 54 |
| Usable winner, amount and place | 51/54 (94%) |
| Same, without portal-only places | 45/54 (83%) |
| Strict: clean winner, right amount, place confirmed | 48/54 (89%) |

- **Winner names not clean:** 1009195 keeps the company's address, 1003768 reads "BENMOU)J AN SAGHRO",
  1014048 lost the word "SOCIETE".
- **No single place (3):** 1014048 and 1014056 cover the Doukkala irrigation area, 1014618 several provinces.
  Leaving them empty is right.
- **Not confirmed (1):** 1004018 is placed in Settat from the portal alone.
- **No wrong place found**, but some are less precise than the notice: 1007174 and 1012043 give the province of
  Mediouna, not the town; 1013749 gives Casablanca, not Roches-Noires.
- The 8 amounts flagged as "in only one reading" were all right.

With the first sample: 215 awards, gate 195/215 (91%), or 176/215 (82%) without portal-only places. This also
meets the PRD's sample of 200 awards.

**Limits.** 60 notices from one region, May to June 2026. One reader, no second check. One notice first failed on a
provider error (502) and passed on a second run; only overload errors (429) are retried automatically.
