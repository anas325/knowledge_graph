# Project match words on a portal batch: the gate fails again

**Date:** 2026-12-29. **Commit:** not recorded.

**Decision.** None yet. The match words stayed frozen since the [first retest](2026-12-29-project-words-retest.md) and were not changed after this one.

**Result.** 4,219 notices listed by the portal and not in the first unseen batch: older bid openings for works, results for supplies, open
notices. Without titles already stored and repeats, 2,598 are left. 447 were read and labelled before the matcher ran (247 picked by words close
to a project, 200 works at random): 43 in a listed project, 16 unclear and left out. Title words only.

| | right | wrong | missed | links right | labels found |
| --- | --- | --- | --- | --- | --- |
| old words | 34 | 1 | 9 | 97.1% | 79.1% |
| new words | 36 | 2 | 7 | 94.7% | 83.7% |
| new words, works | 29 | 2 | 6 | 93.5% | 82.9% |

The gate asks for 98% and 95%: **not passed**.

- **Missed:** five contracts of the Casablanca desalination plant ("station de dessalement de Casablanca", "du Grand Casablanca"), "stade
  de Ben Msik" (one word), "voirie à l'intérieur de Casablanca" (without "ville").
- **Wrong:** "collèges Annasr" in Sidi Bennour; track upkeep that names "LGV" as a maintenance district. The bare word "LGV", added by the
  last fix, has now caused a wrong link in both retests and no right one.

**What it means.** The fixes gained 2 links and cost 1 error. Each new batch brings wordings nobody listed: 84.0% found on the first
unseen batch with the old words, 83.7% here with the new ones. Adding words one by one does not show progress on new titles.

**Limits.** One reader (Claude). Four notices already labelled before were left out. The other 2,147 titles were not read, so more may be missed; the matcher linked none of them.
The misses are few and uneven: five of the seven are one project. Titles and labels: `2026-12-29-project-words-portal-readings.csv`.
Nothing from this batch was stored in the database.
