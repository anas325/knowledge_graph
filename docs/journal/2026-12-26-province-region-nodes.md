# Province and region become nodes

**Date:** 2026-12-26. **Commit:** not recorded. Asked for by the user ("add city or region node"). This reverses the PRD's "Province is a
place level, not a new node type".

**Decision.** `seed.load` adds `:Province` (75, provinces and préfectures) and `:Region` (12) from `seed/communes.csv`. Only the top of
each commune's own chain is linked to its province, so there is one path up from any place:

```
(:Commune arrondissement)-[:PART_OF]->(:Commune préfecture d'arrondissements)-[:PART_OF]->(:Commune city)
    -[:PART_OF]->(:Province)-[:PART_OF]->(:Region)
```

No `:City` node: a city is already a `:Commune` (Casablanca is `6141010`).

A tender has one `LOCATED_IN`, to the most precise place known: commune, else province, else region. `how` keeps the evidence.

**Why.** 1,129 of 4,118 tenders had no `LOCATED_IN`: 799 known only to the province, and 330 with no single place, which a query by place
missed without a word.

**Result**

| Linked to | Tenders | Of which results |
| --- | --- | --- |
| Commune or part of a city | 2,989 | 1,050 |
| Province | 799 | 236 |
| Region | 321 | 124 |
| Nothing: national or outside the region | 9 | 1 |

All 1,552 communes reach their region by exactly one path. Going up from the tenders, every province has the same number of results as in
silver, and no tender is counted twice. Counts and the awarded total equal silver.

**Limits**

- A link to the region means "somewhere in the region". For 118 tenders the only evidence is that the portal search on the region's provinces returned them; a few others also have works elsewhere (Casablanca and Agadir).
- Five results with lots in and outside the region are placed outside it (Rabat 3, Tamanar, Had Al Gharbia; 39.4M MAD), because a tender
  keeps one place. They are missing from totals of the region.
- The nodes do not say whether a province is officially a province or a préfecture: the seed file does not.
- Population stays in PostgreSQL.
