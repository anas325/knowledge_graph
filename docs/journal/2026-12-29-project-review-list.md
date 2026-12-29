# A review list for tenders near a major project

**Date:** 2026-12-29. **Commit:** not recorded.

**Decision.** Strict words (`match`) link a tender by themselves. Loose words (`near`, new column of `seed/projects.csv`) only put it on a
review list, where a person says "same" or "different". The answer is a line of `seed/project_link_decisions.csv`. Reason: three batches of
unseen titles each brought wordings nobody had listed ([portal batch](2026-12-29-project-words-portal.md)); a miss should become a question.

**What changed**

- Strict words fixed for the errors of the portal batch: bare "LGV" removed, schools named Annasr excluded, desalination plant, Ben Msik
  stadium and Casablanca roads widened.
- The monitor's `/review` page shows each tender with its details, the tenders already linked to the project and the stored file. Its two
  buttons write the decisions file, and nothing else. Links change at the next `silver.build`.
- `seed/project_link_suggestions.csv` holds Claude's suggestions, from titles only. They link nothing.

**Result.** The list started with 35 tenders. Words frozen, then 1,618 unseen titles of services (studies, supervision, upkeep) taken from the
portal. 309 were read and labelled before the matcher ran: 55 tenders with 61 links, 24 unclear and left out.

| | links |
| --- | --- |
| linked, right | 47 |
| linked, wrong | 3 |
| not linked, on the review list | 8 |
| lost: neither linked nor listed | 6 |

Links right: 94.0% (gate 98%). Labels linked: 77.0% (gate 95%). Linked or listed: 90.2%. **Gate not passed.** The list would hold 5 other
clear titles for nothing, and 12 of the 24 unclear ones. On the labelled titles used to write the words, the check passes with no error;
that says nothing about new titles.

- **Lost:** five of the six are station names in tenders covering several stations; the sixth is the RN1 in a tender that also names the RP3317.
- **Wrong:** the station "Nouveau Terminal Aéroport" taken for the terminal, the station "Grand Stade" taken for the stadium, and the old medina
  of El Jadida taken for that of Casablanca.

A title that already has a link never goes on the list, so a wrong or partial link hides what is missing. That explains five of the six losses.

**Limits.** One reader (Claude), who also wrote the words. Services only, not works. The other titles were not read. Nothing from this batch
was stored in the database. Titles and labels: `2026-12-29-project-review-list-readings.csv`.
