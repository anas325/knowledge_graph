# HCP 2024 communes as the place seed

**Date:** 2026-12-22. **Commits:** `59dbab1`, fixed in `8f0a957`.

**Decision.** Places come from the HCP 2024 census list, kept as a CSV in Git and loaded as verified `:Commune`
nodes keyed by HCP code: 1,503 communes, 8 préfectures d'arrondissements and 41 arrondissements.

**Why.** Tenders, news and census need one shared, stable key per place.

**Result.** Commune populations sum to the national total. 13 of the first 15 tender localities matched.

**Limits.** The first build cut 60 names short ("Laamria" became "amria"); this was fixed the next day.
