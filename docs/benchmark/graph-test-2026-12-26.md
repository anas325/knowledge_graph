# The 30 questions, tried on the graph

**Date:** 2026-12-26. **Data:** the graph as loaded that day (4,118 tenders), portal listed on 2026-12-23, results published December 2022
to December 2026. Queries were written by hand by someone who knows the data. This tests what the graph holds, not whether an agent
finds it, and it is not compared with web search. Amounts include those read once; a joint win counts in full for each member.

**13 answered, 13 partly, 4 not.** Rankings and totals for questions 1, 4, 19 and 21 were recomputed in SQL and agree. The others were
not checked a second way.

| # | Question, shortened | Verdict | Answer, or what is missing |
| --- | --- | --- | --- |
| 1 | Communes with most works, 12 months and the year before | Partly | El Mansouria 9,965M (3,405M before), nearly all the stadium; Casablanca 4,279M (2,079M); Bouskoura 184M (667M); Zmamra 103M (85M); Laghdira 92M (0). 84 awarded lots worth 1,004M name no commune |
| 2 | Communes with most planned 2027-2028 | Partly | Casablanca 222 contracts, My Abdellah 41, Ain Harrouda 25. Counts only: plans rarely give amounts after 2026, and 27 of 104 commune plans stop at 2026, so "almost none" cannot be told |
| 3 | Spending per resident | Partly | All years: El Mansouria, Zmamra (20,414 MAD), Nouaceur (18,512). Population is in PostgreSQL, not the graph; same gap as 1 |
| 4 | Shift from Casablanca to neighbours | Partly | 2024 to 2026: Casablanca 1,754M to 4,276M, Nouaceur 927M to 439M, Médiouna 138M to 206M, Berrechid 34M to 97M, Benslimane 92M to 10,320M (stadium). No sign of a shift outside the stadium. Older results may be missing from the portal |
| 5 | Around El Mansouria and Bouznika | Answered | Open: tax training institute, 136.8M. Planned lines with no notice are listed with buyer and month |
| 6 | Where to open a depot | Partly | Bouznika 29 lots, 120M; Berrechid 8, 21M; Had Soualem 1, 8M. Private building is not in the data |
| 7 | Road works by province, six months | Partly | Open: Settat 10 (19M), Casablanca 7 (295M), Berrechid 5 (61M), Nouaceur 5 (297M). Few plans give a month in 2027 |
| 8 | Sites within 30 km of Nouaceur | No | No distances |
| 9 | Water, El Jadida and Sidi Bennour | Answered | 3 open (4.4M, 5.6M, 0.8M), 58 planned. Misses a framework contract over several provinces |
| 10 | Contractors to call in Settat | Answered | SOGETRAMA GLS 53.7M, SAHEL ET SAHARA 16.8M, UBAC 9.5M |
| 11 | Above 10M closing in 30 days | Answered | 35 tenders, 2,656M. For the dates used on 23 December: 41 and 3,005M, as answered then |
| 12 | Roads planned, El Jadida | Answered | 109 lines, 56 with an estimate, 855M; awards shown where linked |
| 13 | Reserved for small firms, Berrechid | Partly | 10 contracts, 2 buyers; 156 of 178 lines do not say |
| 14 | Bids against the estimate, roads | Partly | 28 roads linked to a plan: the award is about 5% **above** the plan's estimate at the median. That is not the estimate in the call for bids, which we hold for one result only |
| 15 | Types with fewest bidders | No | No bidder lists |
| 16 | Slowest buyers to publish | Answered | Median 17 days from opening to publication; Oulad Amrane 218, RADEEC 100, commune of Casablanca 89 |
| 17 | Above 20M, Benslimane | Answered | 11 contracts: 7 for the stadium, then GCR 124.9M and ALEQ 72.8M, 53.3M, 47.6M. "Near" is not covered |
| 18 | One company over time (GTR) | Answered | 2024: 9 lots, 773M; 2025: 7, 368M; 2026: 7, 2,926M |
| 19 | Ten largest winners | Answered | TGCC, SGTM, CMS, GTR, EM ENERGIE...: 63% of the total. Without the stadium: TGCC, GTR, MOJAZINE, VIAS...: 44% |
| 20 | Dependent on one buyer | Answered | 9 of the 47 companies with five wins or more, HTCC first (11, all Casablanca Aménagement). SOCADELEG wins in 6 provinces |
| 21 | Often win together | Answered | BATI BUILDING and HTCC (5), MESKI and SOURCE BLEUE (4) |
| 22 | Winners in private-project news | No | No companies from news yet |
| 23 | First large contract | Partly | 41 companies with a first win of 20M or more, but only since December 2022: it lists old firms such as SOGEA MAROC |
| 24 | Plans gone to tender | Partly | 126 of 1,733 works planned for 2026 have a notice. Too low to trust: see gap 1 |
| 25 | Stadium lots | Answered | 8 lots awarded, 13,369M; lot 12 (signage) planned, no notice. Lots 1, 10 and 11 are not in the data |
| 26 | Large works not yet published | Partly | 24 of 50M or more, 2,800M, no notice found. Some may have been published: see gap 1 |
| 27 | Failed and relaunched | Partly | 206 without a winner, 8 cancelled. 84 have a later result with the same buyer and title, found in SQL; the graph has no link. 12 read, all looked like relaunches |
| 28 | Mohammed V airport | Answered | 63 works planned at Nouaceur by the airports office, 1 open. No amounts |
| 29 | Private industry and public works | No | No projects from news |
| 30 | Where Al Omrane plans housing | Partly | 49 of its 78 planned or open works name neither commune nor province |

## Gaps, most useful to fix first

1. **Tenders between closing and result are invisible.** Calls for bids were first collected on 23 December 2026. One that closed before
   and has no result yet looks as if it was never published. Hurts 24, 26 and 14. Regular collection fixes it with time; nothing recovers
   the past.
2. **Failed tenders are not linked to their relaunch** (27). Same buyer and same title already finds 84 of 214.
3. **The stadium swamps every total:** 13,369M of 29,903M. A `:Project` node for it would let answers show both figures (1, 4, 17, 19, 25).
4. **Neighbouring communes and distances** (8, and "near" in 5, 10, 17).
5. **Roads offices' works stop at the province** (1, 3). Road and kilometre marks could place them.
6. **Companies from the news** (22, 29): PRD milestones 2 and 3.

One wrong place was seen: 893656 fits out stadiums in four cities, one lot each, and all four lots count for Casablanca. The place is held per tender.

## Rules for the MCP tools

- Add up Casablanca by following `PART_OF` from its arrondissements.
- For what is still to come, leave out planned contracts that a notice points to with `PLANNED_AS`. El Mansouria otherwise shows 8,832M
  planned, mostly stadium lots already awarded.
- Compare `deadline` with today; `stage` is as of the last listing.
- Sorting downwards puts empty amounts first: filter them out.
- Say how many tenders have no commune, no type or no amount whenever a total is given.
