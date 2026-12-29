# An LLM finds project links but cannot be trusted to make them

**Date:** 2026-12-29. **Commit:** not recorded.

**Decision.** An LLM now reads the titles that the match words leave without a project (`tenders/project_judge.py`). Its "same" answers only
put a tender on the review list. The strict words, plan links and hand decisions still make every link.

**Why.** Each new batch of titles brought wordings nobody had listed ([review list](2026-12-29-project-review-list.md)). The question was
whether a method without word lists does better.

**How it works**

1. A title is compared with each project's name and already linked titles (words, and pieces of 4 and 5 letters, weighted by rarity). The six
   closest projects are kept. A title scoring under 0.2 with all of them is not asked about.
2. The LLM (`nvidia/nemotron-3.5-super-vl:free`, reasoning off, three titles per request) gets the title, the buyer and, for each project, its
   name, builder, note and three known tenders. It answers same, different or unsure, with a quote.
3. Answers are kept in `tender_project_judgements` (append-only, per model and prompt version). A title is not asked twice about a project.

**Result.** Measured on the three unseen batches: 1,251 titles, 179 links. The prompt was frozen after a trial on 30 older
titles. "Words" are the match words as they were before each batch was seen.

The right project was among the first six for 178 of 179 links, and 773 titles were close enough to ask about.

| | right | wrong | links right (gate 98%) | links found (gate 95%) | found or on review |
| --- | --- | --- | --- | --- | --- |
| words | 146 | 8 | 94.8% | 81.6% | 81.6% |
| LLM alone | 173 | 72 | 70.6% | 96.6% | 96.6% |
| LLM, quote must be in the title | 171 | 71 | 70.7% | 95.5% | 95.5% |
| link only if both agree, else review | 145 | 3 | 97.97% | 81.0% | 97.2% |

Links right / found per batch: words 95.5/84.0, 94.7/83.7, 94.0/77.0; LLM 72.3/97.3, 60.6/100, 78.1/93.4. **No variant passes the gate.**

- **Wrong:** upkeep of places that exist (port, tramway, treatment plant), other Casablanca roads taken for the listed ones, works on the old
  railway taken for the high-speed line, and stations taken for the stadium or terminal although the prompt warns of it.
- **Missed:** six links, three of them the airport station in tenders covering several stations.

**What the review list gains.** On the titles the words did not link, 27 links were missing. The "same" answers list 24 of them, in 111 titles:
59 of the 81 clear ones belong to no project asked about, and 30 are unclear. So about one clear title in four is a real find. Adding the
"unsure" answers lists 26 more titles and no more links, so they are stored but not listed.

**First full run (2026-12-29).** 1,510 stored titles in 508 requests, just under two hours; 204 got a "same". Claude decided the first 65 tenders
listed while it ran: 2 belong to their project, 63 do not. After that, 176 tenders (156 different titles) waited on the list, 166 of them
there only because of the LLM.

Claude then sorted those 176, reading notices and plan pages where the title was not enough: 11 plan lines and awards belong to their project
(one of them was not listed itself), 151 tenders do not, and 15 are left for the user. The 11 are the Bouskoura equestrian centre (5, following the user's earlier
decisions on the same site), the El Jadida racing track (2), the lots of the Al Manbaa sports complex in plan g3h 32315 (3) and a power line of
the Ben Ahmed water supply (1).

**Found on the way: a plan read wrongly.** In plan g3h 32315 four headings were spread over several cells by the OCR, so they were read as
contracts and the lines under them took the heading above. Four project links were wrong (`:18`, `:32`, `:33`, `:35`), and five of the labels
of 2026-12-28 repeated the error. `seed/plan_corrections.csv` now has the fields `project` (the right heading) and `heading` (not a contract);
the labels are corrected, and two awards are tied to their plan line by hand. The parser is unchanged: a new version would renumber
the lines that the hand decisions point to. After the rebuild: 252 links (240 before), 190 plan links (189), awarded total unchanged.

**Labels follow the hand decisions.** The user linked the last 15 tenders on the review page; one, `o8p:33213:220` (Casa-Sud station), was
then taken back because the plan line names no station. Six hand decisions differed from the labels of 2026-12-28, which put the gate at
97.5%. Those six labels were changed to the decisions, so the gate shows 244 right, 0 wrong, 0 missed. That is agreement by construction,
not a better matcher: on the last unseen batch the rules still fail (94% right, 77% found).

**Limits**

- One reader (Claude) made the labels, and wrote both the words and the prompt after seeing the errors of these batches. A new batch is needed.
- The gain over the loose words (`near`) is small where both were tested blind: 93.4% found or listed against 90.2%, on 61 links.
- A tender that already has a link is not asked about, so a second project it belongs to stays unseen.
- The version in the code ranks with all stored titles instead of the labelled ones. It gives the same shortlist result on the batches (178 of
  179); the LLM's answers were not measured again.

Every answer: `2026-12-29-project-llm-judge-answers.csv`; titles and labels are in the readings file it names.
