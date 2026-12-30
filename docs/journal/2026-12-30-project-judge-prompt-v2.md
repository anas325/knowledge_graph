# The LLM step for project links is taken out: a second prompt is better, still mostly wrong

**Date:** 2026-12-30. **Commit:** not recorded.

**Decision.** The LLM step is out of the daily run and its answers are off the review list; the match words alone link and list tenders. The new
prompt is not put in the code. This follows the rule set before the test: keep the LLM only if most of its suggestions on fresh titles are right.

**Effect.** The 270 project links do not change. The review list goes from 25 tenders to 1: the 24 others were there only because of the old prompt, and
no title among them clearly names the project suggested. The code (`tenders/project_judge.py`) and the stored answers stay; `JUDGE_ON_LIST` in
`silver/project_match.py` shows them again.

**What changed in the prompt.** For each candidate the LLM first copies the words of the title that name the project, then answers. A town, a buyer
or a kind of works is said not to name one. A "same" counts only if at least half of the longer words copied are in the title. Full text:
`2026-12-30-project-judge-prompt-v2.txt`. It was tuned on 207 titles of earlier batches, then frozen with the match words before the draw.

**Batch.** 9,839 titles listed by the portal for our region and not used before, of which 2,830 are close enough to a project for the LLM to be asked. 500 were read and
labelled before the words or the LLM ran on them (the 350 closest, 150 at random from the rest): 37 links, 10 unclear and left out. Mostly works this time.

**The match words alone**

| | links |
| --- | --- |
| linked, right | 27 |
| linked, wrong | 2 |
| not linked, on the review list by its words | 9 |
| lost: neither linked nor listed | 1 |

Links right: 93.1% (gate 98%). Labels linked: 73.0% (gate 95%). Linked or listed: 97.3%. **Gate not passed.**

- **Wrong:** the old medina of Azemmour, taken for Casablanca's; tram tickets, taken for the T3 and T4 lines.
- **On the list:** five titles that say "la LGV" without "ligne à grande vitesse", three for the Grand Stade, one for the Larbi Zaouli stadium.
- **Lost:** the sand track for horse races at El Jadida.

**The LLM on the 469 titles without a link**

| | words only | old prompt | new prompt |
| --- | --- | --- | --- |
| of the 10 links the words did not make, suggested | 9 | 9 | 10 |
| clear titles suggested | 13 | 46 | 26 |
| of them, for nothing | 4 | 37 (80%) | 16 (62%) |
| words and LLM together: links shown | 9 | 10 | 10 |
| words and LLM together: titles for nothing | 4 | 39 | 18 |

The new prompt more than halves the false alarms and loses no link. Still, 16 of its 26 suggestions are wrong, and beside the words it finds one more link
for 14 more titles to read for nothing. In the batch before, the old prompt also added one link to the words, for 43 titles. The remaining errors are of the same kind:
works of the same type in the same town (port, airport, road signs), or a station or road that the title does not name.

**Limits.** One reader (Claude), who also wrote the words and both prompts. 37 links are few: one link moves the figures by about 3 points. The
sample leans towards titles close to a project, so false alarms are more frequent here than in the whole list. One run per prompt, on one free
model. Nothing was stored in the database. Titles, labels and answers: `2026-12-30-project-judge-prompt-v2-readings.csv`, now also read by
`seed.projects --check`. They can no longer serve as an unseen test.
