# Fact lists for the other 20 benchmark questions

**Written 2026-12-28. As of 26 December 2026**, the date of the [first 10 lists](fact-lists-2026-12-26.md). The facts and traps are in
`Pipelines/evals/questions.yaml` (not repeated here); this file says where they come from and how far to trust them.

**Limits**

- **Totals and rankings are not independent of the graph.** They were computed in PostgreSQL from the `silver` tables, which the graph is loaded
  from. A wrong amount, place or company name there counts as right for the graph. The first 10 lists were checked against notices and press.
- The database held collections up to 28 December; the lists and the agents use 26 December as today.
- One person, Claude, wrote the lists.

| # | Source | Method and doubt |
| --- | --- | --- |
| 1 | silver awards | Lots of works by opening date, 27 Dec 2025 to 26 Dec 2026 against the year before; arrondissements counted in Casablanca. 64 and 86 lots name no commune |
| 2 | silver plans | Current works lines, years 2027 and 2028, counted per commune. 226 lines name no commune |
| 3 | silver awards, HCP population | All years, communes of the region. Stadium not removed |
| 4 | silver awards | By year of bid opening and province of the place |
| 6 | silver awards and plans | Commune only. No private demand |
| 7 | silver open notices and plans | "Road" is the title-word type |
| 8 | silver, and the airport facts of question 28 | No distances exist: any sensible large site nearby counts |
| 9 | silver, [earlier answers](answers-2026-12-23.md) | Water is the title-word type |
| 10 | silver awards | Only 7 lots in the last 12 months |
| 14 | silver plan links, one web search | 33 one-lot road awards linked to a plan estimate: median 4% above, 7 below. No published average found |
| 15 | one web search | No bidder counts collected; no published figure found |
| 16 | silver tenders | Median days from opening to first publication, buyers with 5 results or more |
| 19, 20 | silver awards, company keys | Company names matched by rule |
| 22 | web search | [Le360: TGCC and Accor](https://fr.le360.ma/economie/tgcc-sassocie-a-accor-pour-lancer-un-hotel-pullman-a-bouskoura_RN2ONBYJNVAFZNRRQ3377IEMTI/). Only one private project was found |
| 23 | silver awards | 20M MAD threshold; an answer may choose another if it says so |
| 24, 26 | silver plans and plan links | A missing link is not proof of no notice |
| 27 | silver tenders | Same buyer and exact title, later publication. Recurring yearly contracts may be counted as relaunches |
| 30 | silver plans, [earlier answers](answers-2026-12-23.md) | |

## Corrected after the graph run

The lists were approved as first written. Scoring then showed that the script behind them dropped every award with no opening date (2.0 billion
MAD, among them stadium lots 5 and 8). The corrections were made **after the answers were seen**; both scores are in the
[journal](../journal/2026-12-28-eval-graph-20.md), and the approved version is kept in the run folder.

| Question | Change |
| --- | --- |
| 1, 3, 4 | Totals recomputed with the publication date where the opening date is missing. Question 4 accepts 2026 with or without the stadiums |
| 10 | The list of other past winners was too narrow |
| 27 | The ranges allow for supply contracts listed as works, and for relaunches under a changed title |
| 30 | Two facts removed: an industrial zone and roads that are not Al Omrane housing |
