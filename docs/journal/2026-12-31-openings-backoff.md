# 30 more bid openings, and shorter waits after a drop

**Date:** 2026-12-31. **Commit:** not recorded. **Version:** `opening-v7`, `tenders/openings.py`.

**Run.** `--limit 30`, 10 s between requests, 11:18 to 12:42 UTC, after a night without collecting openings. All 30 came in; 188 are stored. Two drops: a read timeout after 19, and a
connection broken inside a file after 10 more. Each time the first try after 30 minutes worked, so 60 of the 84 minutes were waiting. Neither drop was an explicit refusal.

**Decision (user).** Waits after a drop now double: 2, 4, 8, 16, 32 minutes, then the run stops (before: 30 minutes, three times). They start again from 2 only after 10 openings
since the last wait, so a portal that lets one through and drops us again is not asked every 2 minutes. Tested with a fake portal only; whether 2 minutes is enough for the
real one is not known.

**Two flaws found in this batch, fixed by rules without a new LLM run.**

- `q1s:1066865` gives its prices in euros; they were stored as dirhams in a lot that passed every check. This is the first passing lot known to be wrong; it was found by comparing
  with the award, not by the checks. A price in euros or dollars is now a problem, and the lot is left out. No other stored extract has one.
- "GRP : CAMPEZO/SMP", "GRPT ..." (4 bids) are joint bids, taken for one company. They are now split. No award is written this way.

**Now in silver and the graph.** 181 openings, 139 lots, 403 bids, 446 `BID_ON`, 334 companies; 57 lots left out. 186 extracts read: 144 of 201 lots pass (72%).
Awards unchanged. 47 lots have a provisional winner and an award with an amount: same price in 47, same company in 46. The other is CONSTRUCTION NOUAJA / NOUAIJA, one letter apart;
the new review list put it first. Approved and merged the same day, so all 47 agree.

**Later the same day.** The user confirmed the three look-alike bidder names as the same companies: CONSTRUCTION TRAVAUX ROUTIERS (CTR) / CONSTRUCTION ET TRAVAUX ROUTIERS, EL OUATACAR / OUATACAR,
AFRINOX Il / AFRINOX II. After the merge: 332 bidding companies, 1,013 in all, no look-alike left to decide; bids and awards unchanged.
