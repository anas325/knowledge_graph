# Data sources to add

**Status:** tender portal done, the rest not started (listed 2026-12-23, updated 2026-12-28). Links for the sources already in the PRD are in `docs/PRD.md`, "Data
sources". Sources marked (new) are not in the PRD: their access, cost and terms are **unchecked**, so check those
before building anything. Add a source only if it helps answer one of the 30 business questions.

## First

- **Company register, OMPIC / DirectInfo (new):** official names and registration numbers, to merge spelling variants
  and separate similar names. Detailed records may be paid. Store companies only, no private individuals.

## Next

- **HCP business establishments by commune:** existing activity, to compare with new spending.
- **Large public buyers' own sites (new):** ONCF, ADM, ONEE, Nouaceur airport works. May hold tenders missing from
  the portal; check the overlap first.
- **World Bank contract awards; AfDB and EIB projects (new):** donor-funded projects. May repeat portal tenders, so
  they need merging.
- **Casablanca urban agency, AUC (new):** plans and approvals, an early sign of private building, the biggest gap.
  Commune-level data may not be public.
- **OpenStreetMap:** roads, depots and shops, for the depot-location question. Shop coverage is likely uneven.

## Checks on coverage, not graph facts

- **Investment centre (CRI) yearly report:** totals only; shows how much private investment is missing.
- **Cement sales and Bank Al-Maghrib property figures (new):** can confirm a building trend; probably too broad for
  communes.

## Later

- More news feeds, the Official Bulletin, Casablanca exchange data. Matching news to companies and places comes first.

## Done

- **Major projects, entered by hand:** 51 projects in `Pipelines/seed/projects.csv`, linked to their tenders in silver and the graph.
  Big tenders outside the list are in `big-tenders-without-project.md`.
- **Tender portal, open notices and buyers' plans:** collected by `tenders/upcoming.py`. Plans from before 2026 are in
  `older-plans.md`.
- **Tender portal, older results:** every result on display is stored, December 2022 to December 2026 (1,485 notices on
  2026-12-28), more than the 12-24 months milestone 5 needs. 2023 has about 18 tenders a month against 36 in 2026: real
  growth, or older notices no longer on display; not known which.
- **Tender portal, failed tenders:** 208 unsuccessful and 8 cancelled, from the result notices. Not checked: whether the
  portal also lists cancellations separately.
