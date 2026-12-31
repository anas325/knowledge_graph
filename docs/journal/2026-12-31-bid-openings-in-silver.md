# Bid openings in silver

**Date:** 2026-12-31. **Commit:** not recorded. **Version:** `opening-v7`.

**Decision.** `silver/openings.py` writes the bid openings into four silver tables: `openings`, `opening_lots`, `bids`, `bid_companies`. Only lots that pass
every check go in; `openings.lots_left_out` counts the others. The committee's choice is called provisional everywhere, and the award stays in `silver.lots`.
Bidders share `silver.companies` with the winners of awards, by the same name rules, so one can ask who bids against whom. Not in the graph yet, and
collecting and reading new extracts is not in the daily run.

**Rules.** The same file put online twice by a buyer counts once (5 repeats among 157). An opening is linked to its result and to its call for bids by buyer,
reference and title, as open notices already are; no link when several fit.

**Result.** 152 openings, 119 lots, 345 bids (287 with a price), 291 companies, 188 of them never seen as a winner. 48 lots are left out. Award totals did not change
(29,970.1 M MAD, 1,443 tenders).

**Check against the published awards.** 68 openings have a result in silver; 55 of them have a usable lot. The two are read from different documents, by different prompts.

| | |
| --- | --- |
| Lots with a provisional winner and an award | 42 |
| Same price, to one dirham | 42 of 42 |
| Same company | 38 of 42 |
| Other lots: no award on both sides | 13 of 13 (2 of them "cancelled" here and "unsuccessful" in the result) |

The 4 other companies are the same firm spelled differently (same tender, same price): BAQELF / BAQELEF, 2L A OUVRAGE with and without "STE", YOURAB with a stray V,
ETABLISSEMENT ASSREM NEGOCE with a stray L. Approved and merged the same day in
`seed/company_aliases.csv`; the table shows the figures before the merge, and after it all 42 agree.

**Why the name check missed them, and two changes.** Names merge by themselves only when equal after clean-up. Three pairs were on the look-alike list of
`silver.build --review` (88% alike or more), waiting for approval; "Sté2LA OUVRAGE" / "2LA OUVRAGE" was at 87%, so not listed.

- Clean-up now also drops "L'" before "Etablissement" and "Sté" stuck to a digit. 3 of 1,216 stored spellings get another key, all three rightly.
- The review list now starts with winners named differently in the opening and in the award of the same tender at the same price. Nothing merges by itself.
  Tried without that day's four merges: the clean-up joins two pairs, the new list shows the other two and nothing else.

**Limits.** This checks winners only: losing bidders and their prices rest on the extracts read by eye. The lots left out are not a random part, so rates over all lots
(bids per lot, share of single bids) may be off. The winner is not always the cheapest bid (17 of 61 lots with several prices), so do not guess it from the price.
