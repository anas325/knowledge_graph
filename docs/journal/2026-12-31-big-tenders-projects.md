# Every big tender has a project or none

**Date:** 2026-12-31. **Commit:** not recorded. **Files:** `seed/projects.csv`, `seed/project_link_decisions.csv`, `silver/project_match.py`.

**Before.** 91 awards of 20M MAD or more (4,249M MAD) and 21 open notices (2,197M MAD) had no project.

**Rule used.** A project is one works site or named programme with at least two contracts found (one put out to tender again does not count as two, except for the
Sidi Bernoussi industrial zone, announced as a first tranche). Yearly upkeep is not a project, however large. A tender that fits no project gets the new decision `none`.

**Result.** All 112 titles read, and the buyers' reference numbers with them:

- 25 projects added (51 to 76). The largest: pavements and streets of Casablanca (515M MAD), RP3011 in Bouskoura with its railway bridge (500M), tracks of Sahel Oulad H'riz (162M).
- 1 tender linked to a project already listed: the Ain Harrouda railway bridge (`o8p:778004`, 89.5M MAD). Its reference `T010/PLGV` is the only evidence, but the 7 other
  ONCF tenders with `/PLGV` all belong to the high-speed line.
- 65 marked `none`, two of them by the user: `o8p:1044129` and `o8p:781352`, roads in Bouskoura that are not part of the RP3011 works.

The 25 projects took 46 of the 112, and their smaller contracts too: 119 links, 2,594M MAD awarded. Awards in a project are now 25,147 of 29,970M MAD.

**Checks.** `seed.projects --check` still passes: 244 links right, 1 wrong, 0 missed. The "wrong" one is `o8p:778004`: the label was given from the title, before the reference was
looked at, and is left as it was. The labels were made for the 51 older projects, so the check now leaves the 25 new ones out: **their match words were read title by title
on stored tenders, never tested on unseen ones.** Total awarded unchanged (29,970M MAD).

**Kept from now on.** `silver.build --review` lists any new award or open notice of 20M MAD or more without a project or `none`.
