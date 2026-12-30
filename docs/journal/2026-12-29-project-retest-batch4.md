# Project links on a fourth unseen batch: the gate fails again

**Date:** 2026-12-29. **Commit:** not recorded.

**Decision.** None yet. Match words, matcher and LLM prompt were frozen before the draw and were not changed after it.

**Result.** 10,505 titles listed by the portal for our region: bid openings for works (all) and services (5,850 of 6,499, time limit), completion reports. Without titles already
stored, used in an earlier test or repeated, 6,384 are left. 500 were read and labelled before the matcher ran (the 400 most like a project's
tenders, 100 at random): 27 tenders with 29 links, 15 unclear and left out. Title words only.

| | links |
| --- | --- |
| linked, right | 23 |
| linked, wrong | 1 |
| not linked, on the review list by its words | 5 |
| lost: neither linked nor listed | 1 |

Links right: 95.8% (gate 98%). Labels linked: 79.3% (gate 95%). Linked or listed: 96.6%. **Gate not passed.** The batch before gave 94.0%,
77.0% and 90.2%: with 29 links, one link moves these figures by 3 to 4 points, so this is not a measured gain.

- **Wrong:** the audit of the tram operator, taken for the T3 and T4 lines.
- **On the list:** a study of the RN1, RR313 and RP3317 for the Grand Stade (3 links; the title also names the stadium, so no link was made), the
  Ech-Challalate reuse study, and a high-speed line survey whose title also names the Grand Stade.
- **Lost:** the contract to run Casablanca's waste landfill (`dechets-mediouna`).

**The LLM on the same batch.** It was asked about 397 titles without a link. It said "same" for all 6 links the words did not make, the lost one
included, so every link was linked or listed. But of the 49 clear titles where it said "same", 45 belong to no project. The words alone would list 7
clear titles for nothing; words and LLM together 50. The LLM found one link the words did not list and added 43 titles to read for nothing. Its usual
error is to accept any work of the same kind in the same town (road markings, sports halls, port upkeep).

**Limits.** One reader (Claude), who also wrote the words and the prompt. All 29 links are in services; the works in the sample gave none, so this says nothing
about works. The random titles gave none either. The other 5,884 titles were not read; the matcher linked 6 and listed 11 of them. The portal cuts long
titles, which made some unclear. Nothing was stored in the database. Titles and labels: `2026-12-29-project-retest-batch4-readings.csv`, now
also read by `seed.projects --check`. They can no longer serve as an unseen test.
