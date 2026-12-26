# Tenders loaded into the graph

**Date:** 2026-12-26. **Commit:** not recorded.

**Decision.** `silver.graph` writes the tender part of the graph from silver, in the shape of
[the design](2026-12-26-tender-graph-design.md). It checks everything first (keys unique, every relation has both ends), removes the
buyers, tenders and lots, and writes them again. Articles, communes and companies named in the news stay. The proposal page in
`docs/backlog/` is deleted; the properties are in the data dictionary.

**Choices made while building**

- A company in the news and a winner share one node when exactly one news company has the same key as in silver (legal form and spaces
  aside). There were no news companies in the graph, so this was only tried on made-up ones.
- Confidence is the share found right by hand: winners 100 of 105, clear plan links 74 of 76, likely ones 22 of 28, types 4 wrong on 100
  titles. Places have none, as they were not measured in the same way; `how` gives the evidence.
- Lots of open notices are not loaded, only the notice's estimate.

**Result.** 4,118 tenders (1,411 results, 138 calls for bids, 2,569 planned), 1,534 lots, 277 buyers, 789 companies. Every count and the
awarded total (29,902.8M MAD) equal silver. A second run gives the same counts. A load takes about 2 seconds.

**Limits**

- `stage: "open"` is as of the last listing (2026-12-23): some deadlines have passed since. Compare `deadline` with today.
- Tried with nine queries, two of them compared with SQL. The benchmark questions have not been run.
- Still missing for the benchmark: neighbouring communes and distances (questions 5, 8), a link from a failed tender to its relaunch (27),
  a node grouping the stadium's tenders (25), company matching with the news (22, 29).
- The graph is not refreshed by itself: run `silver.graph` after every `silver.build`.
