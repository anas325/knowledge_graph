# A silver layer for awards; Python now, dbt for gold

**Date:** 2026-12-25

**Decision.** The existing award tables become the bronze layer and stay untouched. `silver.awards` rebuilds clean, linked tables from
them in the schema `silver`. Doubtful amounts are kept and flagged. Company names merge by safe rules only; look-alikes wait for a
decision in `seed/company_aliases.csv`.

**Why Python and not dbt.** dbt on PostgreSQL runs SQL only, and place matching, page parsing, amount repair and name cleaning are
already Python. dbt fits the gold layer (totals per commune, company and buyer), which will read silver as its source.

## Amounts read on the scans

87 lots were read by eye: all that were rejected, missing or contradictory (except two in another currency), and every single
reading above 20 million MAD. Of the 60 large single readings, 57 were right. The other three:

- 916604: `438 948 00` had lost its comma and was read as 43,894,800 instead of 438,948.00. A new rule rejects this pattern.
- 893563: lots 2 and 3 had each other's amount, and one had the wrong winner. OCR mixed the table rows.

722906 and 722352 (one tender) named a wrong winner: the notice lists all bidders, and AMEROUT won.
Three notices listed their single lot twice; the copy is dropped.

## Result

| | Awarded lots | Million MAD |
| --- | --- | --- |
| Confirmed | 991 | 28,585 |
| Single reading | 269 | 1,178 |
| Rejected or missing | 3 | - |
| **Total in silver** | **1,263** | **29,763** |
| Same lots as extracted | | 42,363 |

False amounts had added about 12.6 billion MAD. 1,462 notices make 1,411 tenders, 133 buyers and 774 companies (808 before the merges below).

## Company merges

25 groups of look-alike names (34 spellings) were approved and merged; ORTIS / OTIS MAROC and DAHMANE / HACHLAF stay apart. List and
reasons: `docs/backlog/company-look-alikes.md`. They rest on names and works won, not on a company register.

## Checks

- Bronze: row counts and content hashes unchanged. Two runs give identical tables. Every notice belongs to exactly one tender.
- The 15 amounts known to be wrong are all corrected.
- 60 hand-read notices: amounts 54/54, winners 54/54.
- 30 random amounts confirmed by both readings, not looked at before: 30/30 right.
- Every award above 300 million MAD has been compared with its scan: all right in silver.

## Limits

- 268 lots below 20 million MAD rest on one reading and were not checked. In the large ones, 3 of 60 were wrong.
- 30/30 still allows an error rate of up to about 10%. Two readings can also share a mistake.
- Winner names are not checked as widely as amounts; the swapped lots were found only because their amounts were large.
- Four lots stay open: 931509 (the notice itself prints `4 590 00,00`), 970702 (ROUANDI: one publication says 50.1 million, the other
  51.1; the later is used), 745968 and 1068273 (other currency).
- AO03/2023 of the Casablanca equipment directorate has two winners in two notices, so it stays two tenders.
