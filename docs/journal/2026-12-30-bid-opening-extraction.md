# Read bidders and prices from the bid-opening extracts: first test

**Date:** 2026-12-30. **Commit:** not recorded. **Version:** `opening-v7` (tables below: v4, v5), `nvidia/nemotron-3.5-super-vl:free`.

**Decision.** `tenders/openings_extract.py` reads each extract into lots and bids: company, price offered, price after the committee's check, and
chosen / eliminated / not chosen. The model only copies the lists of the minutes, one line per company; code puts them together and lists the problems.
A lot counts as usable only with no problem. Bidders' addresses and people's names are left out. Run on the 121 stored extracts that have a file; nothing reads the result yet.

**Why this way.** Asked for nested JSON (v1), the free model left the prices empty and called nearly every bidder eliminated. Plain lines with a status
per company (v2) gave the prices, but lost 4 eliminated companies of 13 in one extract without any sign. Copying each list on its own (v3) fixed that.

**Result.** 20 extracts not used while building it, from the 14 portal buyer codes stored so far, read by eye before the parser was written
(`2026-12-30-bid-opening-readings.csv`: 21 lots, 63 bidders, 52 with a price).

| | v4, first run | v5, rerun |
| --- | --- | --- |
| Final prices right | 52 of 52 (100%) | 52 of 52 (100%) |
| Bidders found | 62 of 63 (98.4%) | 62 of 63 (98.4%) |
| Bidders invented | 3 | 3 |
| Status right | 61 of 63 (96.8%) | 60 of 63 (95.2%) |
| Outcome of the lot right | 21 of 21 | 21 of 21 |
| Lots fully right | 17 of 21 (81.0%) | 16 of 21 (76.2%) |
| Lots passing every check | 15 of 21 (71.4%) | 13 of 21 (61.9%) |
| Lots passing but wrong | 1 | 0 |

The official score is v4. Its one wrong lot that passed had an eliminated bidder shown as not chosen in a tender without a winner; v5 only adds the check
that catches this, so its figures are not from unseen extracts. The prompt is the same: the one status that changed is the model answering differently.

**Errors seen.** The country column of ONEE's list read as part of the name ("STE SJS MAROC MAROC"); "SBO" read by OCR as "5860" in one list and right in
the others; a company eliminated from one lot not reported; the list of eliminated companies skipped when every bidder is in it. In each run some lots were
flagged without a real error (3 of 21 in v5): a price seen in only one of the two readings, or a stray number in a table row.

**All stored extracts (v5).** 121 read, none failed: 135 lots, 505 bids, 416 with a price. 83 lots (61.5%) pass every check; 45 extracts have at least one
flagged lot. Causes, counted per extract: a number not used 23 (in 10 of them the only cause; many are dates such as 03.11.2026 or digits run together), no
price for the chosen bidder 10, no price and not eliminated 9, price of the chosen bidder in one reading only 8, a company not in the list of bids received
8, others 13. Real errors seen among them: single-bidder extracts of ONEE whose price was not copied, a minimum and maximum price not handled, the winner
written differently from its price row ("GTR" and "Grands Travaux Routiers").

**Spot check of lots that pass.** 10 extracts at random, not used to build or test (the text of one had been read before), compared with the page images:
47 of 47 bidders, statuses and 40 of 40 prices right. One wrong field: the prices of q1s:1076002 are called TTC, which the page does not say. No check
covers this: in 15 of the 98 lots with prices and a tax label, the text shows no such word (6 of the 15 pass). Do not rely on `price_basis` yet.

**Fixes (v6, v7).** The model now also copies the price beside the winner: it fills the gap of single bidders, is compared with the table of prices, and links a
winner named two ways when the price and a distinctive word agree. Dates and digits stuck to a price no longer count as unused prices. A tax label stays only if
the text has the words. Names are compared without "groupement", "société", "SARL"...: two joint bids had been taken for one. v6 brought a new error: losing
bidders called eliminated, in lots that passed. Since v7 a bidder with a price counts as eliminated only if an "évincés" or "écartés" list of the text names it.
The raw answer is stored from v7 on, so `--report` and `--check` apply today's rules to it without a new LLM run.

| Two samples of 12 extracts, chosen at random and read by eye before seeing the answers | v6 on the first | v7 on the second |
| --- | --- | --- |
| Bidders found; prices right; statuses right | 32/32; 25/25; 30/32 | 36/36; 30/31; 36/36 |
| Lots that pass every check | 12/14 | 9/12 |
| Lots that pass but are wrong | **1** | **0** |

Labels: [first](2026-12-30-bid-opening-readings-2.csv), [second](2026-12-30-bid-opening-readings-3.csv). The second is the score to quote. A code fix made after it ("TROINN.SARL" =
"TROINN SARL") gives 31/31 prices and 10/12 passing there, no longer independent. In the first sample, flags of some extracts had been seen in the v5 report.

**All stored extracts, after the fixes.** 121 read: 135 lots, 514 bids, 426 with a price; **99 lots (73%) pass**, 83 before. 29 extracts are flagged, 45 before,
mostly for real doubts: misread names, a price seen in only one reading, prices given in two parts, a company neither priced nor listed as eliminated. None of the
47 lots read by eye passes with an error.

**Extracts of the 10-second trial (read by the model 30 and 31 December).** 36 new ones, same `opening-v7`, no change of code or prompt since the second sample.
12 of them were read by eye before seeing any answer ([labels](2026-12-30-bid-opening-readings-4.csv)); one has 32 bidders.

| | Third sample |
| --- | --- |
| Bidders found; invented | 57/57; 2 |
| Prices right; statuses right; outcomes right | 47/48; 57/57; 12/12 |
| Lots fully right | 9/12 |
| Lots that pass every check | 7/12 |
| Lots that pass but are wrong | **0** |

The three lots with an error are all flagged: a joint line "KINAPRO - EEZ EQUIPEMENTS" taken for a third bidder, "PROCIVIL SARL" misread as "PROCIVIE SARE" in one
list, and one price of the 32 not copied. The other two flagged lots are right. 32 of the 57 bidders come from one extract, so the bidder figures lean on it.
All 36: 37 lots, 138 bids, 94 with a price; 25 lots (68%) pass, 11 extracts flagged. **All 157 with a file: 172 lots, 652 bids, 520 with a price; 124 lots (72%) pass**, 40
extracts flagged. None of the 59 lots read by eye passes with an error in v7; that is few lots, so rare errors can remain.

**Limits.** 56 extracts read by eye, and only a few with several lots: that case is hardly tested. The labels are Claude's readings, not checked by a second person. All the
extracts stored so far are recent; older layouts may differ. Reading all 4,474 takes one request each, about 5 days of the free limit.
