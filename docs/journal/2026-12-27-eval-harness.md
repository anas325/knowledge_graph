# A basic eval harness, and the first run

**Date:** 2026-12-27. **Commit:** not recorded. **Branch:** `eval-harness`.

**Decision.** `Pipelines/evals` asks one model the same questions in four setups: no tools, web search, graph tools, both. Raw answers with every
tool result are kept, and a second model scores them against the [fact lists](../benchmark/fact-lists-2026-12-26.md).
Answers: `particle-ai/particle-1:free`. Judge: `nvidia/nemotron-3.5-super-vl:free`.

**Why this model.** The best of the free models that answered in a small trial, and the only one to leave out plans already published.
GLM-5.3, Nemotron 3 Ultra and Gemma 4 31B could not be tried: every request was refused or not found.

**Result.** 10 questions, one answer each, 40 of 40 finished. Must-have facts found, a partial fact counting half, after hand checking:

| Question | none | web | graph | both |
| --- | ---: | ---: | ---: | ---: |
| 5, works near the Grand Stade | 6% | 12% | 100% | 100% |
| 11, tenders closing in 30 days | 0% | 8% | 100% | 100% |
| 12, roads in El Jadida | 0% | 22% | 56% | 56% |
| 13, reserved for small firms, Berrechid | 0% | 14% | 36% | 36% |
| 17, winners near Benslimane | 0% | 33% | 100% | 100% |
| 18, GTR | 0% | 10% | 100% | 100% |
| 21, joint groups | 0% | 17% | 92% | 75% |
| 25, Grand Stade lots | 0% | 82% | 91% | 91% |
| 28, Mohammed V airport | 0% | 39% | 17% | 17% |
| 29, industry | 0% | 44% | 12% | 12% |
| **Mean** | 1% | 28% | 70% | 69% |

Traps hit: one in each setup. Tokens per answer: 161,000 with the web, 69,000 with the graph.

**What it showed**

- "Both" never used the web, in any of the 10 answers. It measures the graph a second time, not the combination. The server's instructions tell
  the agent to say so when the graph lacks something; nothing points it to the web.
- RR301 (150M MAD) is listed as still to come, though four awards for it are in the graph: the plan has no `PLANNED_AS` link to them, probably
  because it counts the road's kilometres differently (PK 22 to 67, against 190 to 235 in the notices).
- `GTIC` and `GTIC MAROC` are two companies in the graph, so their wins with GTR count as 3 instead of 4.
- Question 21, both: the agent searched titles for `Stade`, but they are in capitals. It got no rows and stated that no joint win belongs to the
  stadium, which is false (six lots, 12.97 billion MAD). No trap covers this, so the score does not show it.
- Question 13: the two Oulad Abbou amounts and the contracts of three communes are missing from the graph answers.

**Limits**

- One answer per question: differences of a few points mean nothing.
- The judge is weak. 42 verdicts were set by hand, by Claude, who also wrote the fact lists; nobody else has checked them.
- Question 11 does not name the region. The web answer searched the whole country and was scored against Casablanca-Settat only.
- The web setup is a free search engine (Yahoo) and a free model, so it says little about ChatGPT or Claude with their own search.
- The graph was rebuilt by the daily run after the fact lists were written.
- Raw outputs are in `Pipelines/evals/runs/first`, on the local disk only: they hold full web pages.
