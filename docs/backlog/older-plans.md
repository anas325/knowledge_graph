# Download buyers' plans from before 2026

**Status:** deferred by decision on 2026-12-25.

**Why.** We hold only plans listed for 2026 and 2027, but 686 of the 1,411 awards are older than the plans we have for their buyer, and
479 have no plan of their buyer at all. They cannot be checked against a plan.

**What is there.** The portal still serves every plan since 2015 (16,203). Its form offers only recent years, but asking for an older
year returns the whole list on one page of 17 MB.

| Scope | Files | Size | Gain |
| --- | --- | --- | --- |
| The award's own year, or up to two years earlier | 257 | 276 MB | notices whose buyer has a plan: about half to about 88% |
| All plans of the region's buyers, 2023-2025 | about 705 | 825 MB | the same, plus history |

The first scope takes about 3 hours to download (3 s between requests) and 1 hour of OCR. It includes buyers skipped so far: SOREC,
ORMVA Doukkala, SNTL, AMDL, RADEEC, DGAPR and ANEP's regional offices. About 200 notices will stay without a plan: their buyers
publish none (Casablanca Events 57, ADM Infrastructure 37, Douanes 14, Mosquée Hassan II 13).

**First fix:** `parse_plan_list` crashes on a row with an empty year, which appears only in the all-years list.
