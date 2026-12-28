# A list of major projects, entered by hand

Partly replaced by [Tenders linked to major projects](2026-12-28-project-links.md): a title may now belong to several projects, and the links are
in silver and the graph.

**Date:** 2026-12-28. **Commit:** not recorded.

**Decision.** `Pipelines/seed/projects.csv` lists 51 major projects. Each has words that find its tenders by title, so a new lot joins
its project without editing the file. One title may belong to one project only; `seed.projects` reports an error otherwise.

**Why.** The PRD asks for 30-50 known projects. One project is spread over many tenders (Grand Stade de Casablanca: 9 results).

**Result.** The words match 168 of 1,434 results, 14 open notices and 34 planned contracts, with no title in two projects. The matched
results hold 22.2 of the 30.0 billion MAD awarded (74%); without the Grand Stade, 8.8 of 16.6 billion (53%). Eight projects match
nothing: private, bought outside the portal, or (two stations) named only in a line-wide notice. Reading the matched titles found wrong matches, now
excluded (terminals of other airports, a mosque named Annasr, village tracks in Laghdira).

**Limits.** Only matched titles were read; tenders the words miss were not searched for. 20 projects have no status and 7 no place.
Budgets are press figures. Plan g3h 32315 repeats a project name on lines of other works (a sports hall under the Mohammedia roads):
excluded here, not fixed in the plan reading. Nothing is loaded into silver or the graph yet.
