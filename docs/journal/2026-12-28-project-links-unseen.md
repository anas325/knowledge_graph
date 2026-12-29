# Project links on tenders never seen before: the gate fails

**Date:** 2026-12-28. **Commit:** not recorded.

**Decision.** None yet. The match words were not changed after this test, so the result stands as measured.

**Why.** The first test gave 240 right, 0 wrong, 0 missed, but the match words were written with those labels in view. This one uses titles
the project has never stored.

**Result.** Two portal lists we do not collect, for our region: bid openings for works (1,500 newest of 4,479) and results for services (1,250
newest of 2,086). Without titles already stored and repeats, 1,893 are left. Labels were saved before the matcher ran. Title words only.

| | right | wrong | missed | links right | labels found |
| --- | --- | --- | --- | --- | --- |
| all | 63 | 3 | 12 | 95.5% | 84.0% |
| works | 31 | 2 | 10 | 93.9% | 75.6% |
| services | 32 | 1 | 2 | 97.0% | 94.1% |

The gate asks for 98% and 95%: **not passed**.

- **No match words at all** (3 missed): Eco-cité Zenata twice, the Casablanca RER stations once.
- **Wording not covered** (9 missed): "LGV" without "grande vitesse" (2), RN1 pipe and power line moves that do not say "dédoublement" (2),
  "Mobilité Casa Sud", "Stade Hassan II de Benslimane", "modernisation de la RR301", "stade municipal au niveau de l'arrondissement de Sidi
  Moumen", and "Gare Aéroport" without a city name.
- **Too wide** (3 wrong): "Annasr" is also a housing operation in Mohammedia; any RR313 work in Benslimane counts as the widening (2).

**Limits.** One reader (Claude), who also knew the match words from earlier work. 495 titles were labelled: 345 picked by words close to a
project and 150 at random (no project among them). The other 1,398 were not all read, so more may be missed; the matcher linked none of them.
9 titles are unclear and left out. Plan links and the plan's project column were not tested. The results for supplies and the open notices for
works and services were not reached (time limit). Nothing was stored in the database.
Titles and labels: `2026-12-28-project-links-unseen-readings.csv`. Now that they have been read, they can no longer serve as an unseen test.
