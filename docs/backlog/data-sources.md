# Data sources to add

**Status:** not started (listed 2026-12-23). Links for the sources already in the PRD are in `docs/PRD.md`, "Data
sources". Sources marked (new) are not in the PRD: their access, cost and terms are **unchecked**, so check those
before building anything. Add a source only if it helps answer one of the 30 business questions.

## First

- **Tender portal, open notices and buyers' three-year plans:** what is coming next; today only results are stored.
- **Tender portal, cancellations and older results:** failed tenders, and the 12-24 months of history that
  milestone 5 needs.
- **Company register, OMPIC / DirectInfo (new):** official names and registration numbers, to merge spelling variants
  and separate similar names. Detailed records may be paid. Store companies only, no private individuals.
- **30-50 major projects, entered by hand:** links the lots of one project (Grand Stade de Casablanca, Tessema
  stadium). Seed CSV in Git.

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
