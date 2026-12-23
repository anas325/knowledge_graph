# Collect open notices and buyers' plans

**Date:** 2026-12-23. **Commit:** `cc22b95`.

**Decision.** Besides award results, store what is coming next: works consultations still open for bids in
Casablanca-Settat, and buyers' multi-year purchase plans. Raw storage first; plan files are read into fields
separately.

**Why.** Only results were stored, so the data showed past awards and nothing planned. The PRD puts planned
tenders in scope.

**How**

- Open notices: estimate, deadline and place are text on the portal page, so no OCR or LLM is needed.
- Plans: the list is stored for the whole country, the files only for the region's buyers and the national
  builders named in `config/tenders.yaml`. Files are fetched smallest first, because the portal is slow and one large
  file can block the rest.

**Result**

| Measure | Value |
| --- | --- |
| Open notices stored | 127, none failed |
| Still open when checked | 112, all with an estimate, 3,447.1M MAD in total |
| Place of those 112 | 72 commune, 24 province only, 16 none |
| Plans listed for 2026 / 2027 | 1,560 / 12 |
| Plan files wanted / downloaded | 229 / 227; 2 timed out on every try so far |

**Limits**

- The portal keeps one file per buyer and year. It can be an amendment with only the changed lines, so a stored plan
  is not always the full plan, and older versions cannot be recovered.
- The tender files behind open notices are not fetched: the portal asks for the downloader's identity.
- The 16 notices without a place are not fixed yet (for example, "à BOUZNIKA" in a title is not read).
- Runs are manual. A plan replaced between two runs is lost.
