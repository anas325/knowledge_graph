# Nine types of works, from the words of the title

**Date:** 2026-12-26. **Commit:** not recorded.

**Decision.** `silver.work_types` gives each award, open notice and usable planned contract one or more of nine types
(`seed/sectors.csv`): roads, buildings, sport and culture, water and sewage, electricity and lighting, public space, ports airports and
rail, health, education. The rules are word lists on the title, French and Arabic, in `silver/work_types.py`. No LLM for now (user's
choice). A title with no known word has no type, and the word that matched is stored with each type.

**Why.** Benchmark questions ask about roads, water or schools, and nothing in the portal data names them. Ports, airports and rail was
added to the first draft of eight: about 160 titles fit it, most of which had no good place. A school or hospital counts under its own
type, not under buildings. Buildings is a catch-all: offices, housing, markets, cemeteries, walls.

**Result.** With a type: 1,274 of 1,411 awards (90%), 132 of 139 open notices (95%), 1,964 of 2,549 planned works in the region (77%),
3,125 of 4,230 planned works in all (74%). 100 titles not used to write the rules were read (50 awards and open notices, 50 planned works
in the region): 79 right, 4 with a wrong type beside the right one, 17 with none. Two causes were fixed afterwards ("marché au forfait" is
a contract, not a market; "épuration" was missing), so the sample no longer measures the current rules exactly.

**Limits.**

- A place named only as a landmark can still add a type ("parc sur la route Moulay Thami" is also roads).
- Scanning errors ("lvcée"), rare words and vague titles get no type. The buyer is not used, though it would often tell.
- An LLM for the titles without a type was put off. If added, mark those types as such.
- Amounts must not be added across types: a tender with two types counts in both.

## Last 24 awards

The same rebuild brought in 23 of the 24 awards left when the daily limit was reached (`award-v9`). Awarded tenders went from 1,158 to
1,177 and the total with single readings from 29,762.8M to 29,902.8M MAD. `d4q/832916` failed twice more, the answer running past the
4,000-token limit, then went through on the next try: 1,178 awarded tenders.
