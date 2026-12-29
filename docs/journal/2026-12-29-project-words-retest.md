# Match words of major projects fixed; first retest

**Date:** 2026-12-29. **Commit:** not recorded.

**Decision.** Match words of 11 projects changed in `seed/projects.csv` after the [failed test](2026-12-28-project-links-unseen.md): Zenata and
the Casablanca RER stations got words, "LGV" and other wordings were added, "Annasr" leaves out Mohammedia, the RR313 needs a word such as
widening or network moves. The words were then frozen before the retest.

**Result.** On the titles used to write the fixes: 240 right, 0 wrong, 0 missed (first set) and 75, 0, 0 (second set). This is no test.
Retest on 2,646 planned services and supplies of buyers' plans, never used for matching (the matcher reads planned works only). 385 were read
and labelled before the matcher ran, 20 of them in a listed project, 9 unclear and left out:

| | right | wrong | missed | links right | labels found |
| --- | --- | --- | --- | --- | --- |
| old words | 19 | 3 | 1 | 86.4% | 95.0% |
| new words | 19 | 1 | 1 | 95.0% | 95.0% |

The gate (98% right, 95% found) is **not passed**, but 20 links are too few to measure 98%: one error is already 5%.

- Wrong: "maintenance des installations caténaires de la LGV" (`o8p:33213:1`) is the line already in service, not the new one. The bare word "LGV" was added by this fix.
- Missed: "Renforcement feïä RR303" (`o8p:32941:43`), a scan error between two words.

**Limits.** One reader (Claude). The 2,261 lines not read may hide misses; the matcher linked none of them. These lines are studies and supplies, not works,
where the first test was weakest. A larger batch from the portal is still to be tested. Silver and the graph were not rebuilt.
