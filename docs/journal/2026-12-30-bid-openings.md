# Collect the extracts of bid-opening minutes

**Date:** 2026-12-30. **Commit:** not recorded.

**Decision.** Collect every extract of bid-opening minutes (*extrait de PV*) for works in the region, raw only, with `tenders/openings.py`, in tables of their
own: `tender_openings_raw` and `tender_opening_files_raw`. They stay apart from the result notices because the committee's choice is provisional.
First reading test: [2026-12-30-bid-opening-extraction.md](2026-12-30-bid-opening-extraction.md).

**Why.** The portal displays 4,474 of them, the oldest from January 2023; we hold 1,443 results. An extract usually lists all bidders, their prices, who was
eliminated and who was chosen: the bidder lists benchmark question 15 needs. Of 3,794 different titles, 2,678 match no title of our results. Of 12
such extracts read, 11 name a winner and one had no bids. One names a 266.5M MAD winner (Casa Sud mobility, 11 December) not in our results.

**Pace.** Four requests at a time, one second between them, was tried to save time. The first 80 extracts came through, the second half of them slowly; soon
after, the portal dropped every connection for a few minutes. Back at one request at a time, 3 seconds between them, a test of 10 went through, but a longer
run stored 17 extracts, nothing for 11 minutes, 15 more, then nothing for 12 minutes until it was stopped (122 stored in all). Its messages were not seen;
the gaps match the collector's 10-minute wait after a refusal.

Now 10 seconds between requests, and no silent retry of a dropped connection (the portal client made three attempts before reporting one). After a refusal
the run waits 30 minutes; it stops after three waits, unless 100 extracts came in since the last one. Extracts are stored page by page of the list, instead
of after listing all 90 pages.

**Trial at 10 seconds (same day, 15:54 to 17:50 UTC): not slow enough.** 36 extracts stored of the 100 asked for; 158 in all. The portal dropped the first
request, two hours after the last run. After 30 minutes it let 33 extracts through in 20 minutes (one every 32 seconds), then dropped us. After each of the
next two waits of 30 minutes it let one or two through and dropped us again; the run stopped by itself, as designed. The limit looks like a quota over a longer time
rather than a pace, but we were already refused earlier that day, so a rested start may do better: not tested. A full collection in one go is not realistic.

**Other sections looked at, not collected** (works in our region unless stated): cancelled tenders 2,137, closed calls for bids 4,338 (with the buyer's
estimate), terminations 35, completion reports 86, evaluation reports 123, excluded companies (national, with trade register number), purchase orders
(national, about 365,000 results with winner, amount and number of quotes).

**Limits.** Titles were compared exactly, so some of the 2,678 may be results we hold under another wording. The display end date (two or three years after
posting) is not enforced today: extracts past it are still listed. The terms of use were only searched for words on automated collection; none were found.
The PRD's question on the terms stays open.
