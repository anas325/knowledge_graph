# Bids in the graph

**Date:** 2026-12-31. **Commit:** not recorded. **Version:** `opening-v7`, `silver/graph.py`.

**Decision.** A bid is a relation, `(:Company)-[:BID_ON {status, price_mad, bid_no, won, ...}]->(:Lot)`, not a node: the PRD fixes the node types, and a price belongs to one
company and one lot. Members of a joint bid each have a relation, with the same `bid_no` and price. `chosen` is provisional; `WON` stays the only sign of an award.

**Where a bid goes.** On the lots of the published result (68 openings), or else on the call for bids (1). The other 83 become tenders of their own, with the new
stage `opened`: bids opened, no result in our data. Their lots have no amount, so awarded totals cannot change. `bid_lots_left_out` says how many lots of an opening
failed a check. The types of works now also cover openings; the major projects do not, because their matching was measured on other titles.

**Loaded.** 384 `BID_ON` on 119 lots, 291 companies (188 without a win), 84 tenders `opened`. Same as silver on every count; 1,434 wins and 29,970.1 M MAD as before.

**Confidence 0.93.** No error in the 44 lots that pass every check among those read by eye: the lowest share right that would still give no error 1 time in 20.
"59 lots" in the entries of 30 December counts the flagged lots too, which are not loaded.

**Search tools.** A company shows its `bids` (own price first) and `rivals` (same lot, different bid); a lot shows every bid, cheapest first; two companies can be linked by bids
against each other or by the same joint bid. The instructions say the openings are a sample and the choice provisional. `agent_tools.check` has 7 more checks, against
silver; all pass. A session already open must reconnect the server to get them.

**First use, benchmark question 15** (types of works with the fewest bidders). Average bids per lot, a lot may count under several types: water 1.3 (7 lots), public space 1.4 (5),
electricity 2.3 (16), ports and rail 2.5 (13), sport and culture 2.9 (13), health 3.0 (4), roads 3.1 (32), education 3.7 (11), buildings 4.0 (24). Too few lots for a firm
answer, and lots left out may differ.
