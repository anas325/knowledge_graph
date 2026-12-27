# The benchmark questions answered by Claude subagents

**Date:** 2026-12-27. **Commit:** not recorded. **Branch:** `eval-harness`.

**Decision.** The 10 questions of the [first run](2026-12-27-eval-harness.md) were given to Claude Code subagents (Opus 5.6): one kind with only
web search and page reading, one with only the four graph tools. One new agent per question and kind, 20 in all, given only the question.

**Isolation.** Neither kind had file or command tools. A search of the 20 transcripts found no git status, commits, memory or fact lists. The
agents did see the project's folder path. A first test showed the web agent the graph server's usage notes, so that server was switched off
before the web questions were run. GitHub was blocked for the web agents, because this repository is there.

**Result.** 20 of 20 answered. Must-have facts found, a partial fact counting half, after hand checking:

| Question | web, first run | web, Claude | graph, first run | graph, Claude |
| --- | ---: | ---: | ---: | ---: |
| 5, works near the Grand Stade | 12% | 19% | 100% | 94% |
| 11, tenders closing in 30 days | 8% | 8% | 100% | 92% |
| 12, roads in El Jadida | 22% | 6% | 56% | 83% |
| 13, reserved for small firms, Berrechid | 14% | 7% | 36% | 36% |
| 17, winners near Benslimane | 33% | 56% | 100% | 100% |
| 18, GTR | 10% | 0% | 100% | 100% |
| 21, joint groups | 17% | 17% | 92% | 100% |
| 25, Grand Stade lots | 82% | 91% | 91% | 91% |
| 28, Mohammed V airport | 39% | 72% | 17% | 17% |
| 29, industry | 44% | 38% | 12% | 38% |
| **Mean** | 28% | 31% | 70% | 75% |

Traps hit: web 1 (question 5 lists stadium lots 7, 8 and 9 with no award found, though they are awarded), graph 0. Tool calls per answer: web 20.0
(the limit, every time), graph 10.4. Tokens per answer: web 128,000, graph 112,000.

**What it showed**

- Another model changes the means little (web +3 points, graph +5). What each source holds decides most of the score.
- The two sources fail on different questions. The web is far better on the airport; the graph on tenders, awards, GTR and joint groups.
- The graph agent got around two known gaps: it matched the RR301 plan to its four awards by length and amount, and treated `GTIC` and
  `GTIC MAROC` as one company, saying both were inferences. The gaps are still in the graph.
- Question 13 is stuck at 36% with both models: the contracts of three communes and two amounts did not come out of the graph.
- The web found things the fact lists do not have, such as the "Grand El Jadida" programme (question 12) and a reported award of the airport
  interchange (question 28). They earn nothing in this score, and were not checked.

**Limits**

- One answer per question: differences of a few points mean nothing.
- The fact lists may favour the graph: many facts come from the same tender notices and plans the graph is built from. Question 11 does not name
  the region, and the web answer covered the whole country.
- The fact lists, the answers and the final scoring all come from Claude. The judge (`nvidia/nemotron-3.5-super-vl:free`) agreed with
  187 of the 212 final verdicts; the other 25 were set by hand. Nobody else has checked them.
- Not the same conditions as the first run: another search engine and page reader, and the graph may have been rebuilt in between.
- Many web claims rest on search summaries, because several news sites refused the page reader. The answers say which.
- Transcripts, agent definitions and scores are in `Pipelines/evals/runs/claude-agents`, on the local disk only.
