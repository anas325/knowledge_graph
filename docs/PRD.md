# Morocco knowledge graph PRD

Dec 19, 2026 · @anas

## Summary

This project builds a knowledge graph of where money is moving in Morocco, so that an AI agent can answer business questions web search handles badly.

**Problem.** A road tender, its winner and a nearby housing project are often all public, but they sit in different places. Nobody has to connect them, so the signal is lost.

**Solution.** Collect tenders, projects, news and census data every day. Link them by company and commune, and let an agent query the result with sources.

**Already built.** The GDELT pipeline, the Moroccan news RSS feeds and scrapers, basic LLM extraction, and a graph database (assumed to be FalkorDB).

**Status of decisions.** The goal and the direction are agreed. The MCP-first delivery, scope, targets and milestones below are proposals to confirm.

## Users and success

The first user is the builder, working through Claude. Recruiters and business owners come later, because they need a demo page or a full app.

**Questions it must answer**

- Where is building activity growing, and who is behind it?
- Which contractors just won large projects near a given commune?
- Is this company winning more contracts or fewer?
- Where should a building materials supplier open its next depot?

**Success bar:** the same model gives better answers with this system than with web search alone.

| Metric | Proposed target |
| --- | --- |
| 30 business questions, judged blind against Opus 5.5 with web search | Wins at least 20 |
| Claims in answers that carry a source | 100% |
| Extracted facts that are correct, on 100 hand-checked articles | At least 80% |
| Entity mentions linked to a verified node | Measure first, then set a target |
| Awards with a usable winner, amount and place (commune, or province for province-wide works) | At least 80% of 200 sampled |

## Scope of the first version

The first version covers construction in Casablanca-Settat, with at least 12 months of tender history.

**In scope**

- Public tenders, award results and buyers’ planned tenders
- Public and private projects reported in the news
- Commune, company, buyer and sector reference data
- A local MCP server with a small set of read-only tools

**Out of scope for now**

- Stock price prediction for companies listed on the Casablanca exchange
- A tender search engine, since several Moroccan sites already offer one
- A standalone app with accounts and a chat interface
- A custom LangGraph loop, until tests show skipped steps or unsupported claims
- Information about private individuals; people appear only in public business or government roles

## Data sources

Start with the tender portal and the commune files. Tenders are the biggest gap today, and communes are the key that joins everything else.

### Start with these

| Source | What it gives | Access | Freshness |
| --- | --- | --- | --- |
| [National tender portal](https://www.marchespublics.gov.ma) | Notices, tender files, results, cancellations and buyers’ three-year plans ([guide](https://borjmarchepublic.ma/marches-publics/guides/portail-marches-publics-maroc/)) | Scraping, once the terms are checked | Continuous; plans due by the end of March |
| [HCP legal population](https://www.hcp.ma/Population-legale-du-Royaume-du-Maroc-repartie-par-regions-provinces-et-prefectures-et-communes-selon-les-resultats-du_a3974.html) | Population by region, province and commune | Excel, PDF, Word | September 2024 census |
| [HCP business establishments](https://www.hcp.ma/Cartographie-des-Etablissements-Economiques-CEE-2023-2024--principaux-resultats-par-commune-RGPH-2024_a4023.html) | Main results of the establishment survey by commune | Excel | 2023/2024 |
| [Administrative boundaries (HDX)](https://data.humdata.org/dataset/morocco-administrative-boundaries-populated-places) | Boundaries and place codes based on HCP data | Shapefile, Excel, web services | Files from September 2023 |
| [Hespress FR feed](https://fr.hespress.com/feed) | News with full article text | RSS, 10 latest items | Minutes |
| [Médias24 feed](https://medias24.com/feed/) | Business news, summaries only | RSS, 10 latest items, then scraping | Minutes |
| [GDELT 2.0](https://www.gdeltproject.org/data.html) | World news events, themes and article links | CSV files or BigQuery | Every 15 minutes |

Both feeds hold only 10 items, and Médias24’s covered about 90 minutes when checked. Poll them at least every 30 minutes, or articles will be missed.

### Add next

| Source | What it gives | Access | Limit |
| --- | --- | --- | --- |
| [OpenStreetMap extract](https://download.geofabrik.de/africa/morocco.html) | Roads, shops and place names | Daily download, ODbL licence | Shop coverage is likely uneven |
| [World Bank contract awards](https://financesone.worldbank.org/contract-awards-in-investment-project-financing-morocco-projects/DS01041) | Bank-funded contracts in Morocco since fiscal 2020 | API or download, CC BY 4.0 | Bank-funded projects only |
| [Casablanca-Settat investment centre, 2025 report](https://www.casainvest.ma/sites/default/files/2026-06/BILAN%20D%27ACTIVITE%CC%81S%20CRICS%202025.pdf) | Approved private projects by sector and province | PDF, yearly | Totals only, no project names |
| [Casablanca exchange, listed shares](https://www.casablanca-bourse.com/fr/marche-cash/instruments-actions) | Tickers and ISIN codes of listed companies | Web page | Listed companies only |
| [OMPIC barometer, via La Vie éco](https://www.lavieeco.com/?p=445768) | New companies by region and sector | News article | No city figures in the article |
| [data.gov.ma](https://data.gov.ma/data/fr/group/finance?q=investissement) | Investment and industry datasets | Excel, ODbL licence | Many files date from 2022 or earlier |
| [Official Bulletin search](https://www.sgg.gov.ma/Legislation/rechercheSommairesBO.aspx) | Laws, decrees and approvals | Web search | Parsing effort not yet tested |

The investment centre’s totals are a useful check on coverage. It reports 274 favourable decisions in 2025 worth 56.6 billion dirhams, so the graph should hold a visible share of them.

## How it works

Matching is the critical step: it decides whether a tender, an article and a commune end up linked.

*Diagram: Every source passes through matching before it reaches the agent (system architecture · sources to answers)*

## Requirements

Data quality comes before the agent: every later step inherits extraction and matching errors.

### Extraction and matching

- Use fixed node types only: Buyer, Company, Tender, Lot, Project, Commune, Province, Region, Sector, Event, Article.
- Match entities in three steps: alias table, then embedding similarity, then an LLM for unclear cases.
- Match names across French, Arabic and spelling variants, so “AWB” and “Attijariwafa bank” become one node.
- Merge the same story from several outlets into one event with several sources.
- Create unknown companies and projects as `candidate`. Flag unknown communes as probable matching errors.
- Link a fact to the most precise place the source supports: a commune when one is named or known (a hand-checked facility list counts), otherwise the province (HCP province code) at lower confidence, otherwise the region. A city is a commune.

### Seed data

- Load communes, sectors, buyers and companies before adding more news.
- Give seed nodes a stable ID and `verified: true`. The LLM can link to them but never edit them.
- Enter 30–50 major known projects by hand.
- Keep seed files as CSVs in Git, so the graph can be rebuilt from scratch.

### Facts and freshness

- Store source, confidence, `event_date`, `published_at`, `first_seen` and `last_confirmed` on every fact.
- Close an outdated fact with an end date instead of deleting it.
- Mark a project `status: unknown` after 12 months without news or a tender.
- Label causal links “claimed by source” or “inferred”, never as fact.
- Send an alert when a source returns nothing for 24–48 hours.

### Storage

- The graph database holds entities, relations, and text and vector indexes.
- PostgreSQL holds raw articles, tender amounts and census figures, linked to the graph by ID.
- Raw articles are never modified.

### MCP tools

| Tool | What it returns | Priority |
| --- | --- | --- |
| `resolve_entity(name)` | The right entity ID for a name or alias | First |
| `search_projects(commune, sector, dates)` | Matching projects and tenders | First |
| `get_evidence(fact_id)` | Sources and dates behind a fact | First |
| `get_company_profile(id)` | Contracts, projects and partners | Second |
| `compare_communes(ids, sector, period)` | Totals computed in SQL | Second |
| `find_connections(a, b)` | Paths between two entities | Second |

- All tools are read-only, with row limits and timeouts.
- Tools return short facts with sources, not raw pages, because scraped text can contain instructions aimed at the model.
- The query functions live in a plain Python library, with MCP as a thin layer on top.

### Skills

- `location-analysis`: compare at least three communes, check planned tenders, state data dates, list risks.
- `company-check` and `market-scan` follow once the tools are stable.

## Milestones

Each step has a gate. If a gate fails, fix that step before starting the next one.

1. **Prove the need.** Write 30 business questions and run them through Opus with web search. Answer 10 of its failures with data gathered by hand.
   - Gate: the hand-gathered data makes the answers clearly better.
2. **Check current quality.** Review 100 random articles already in the graph.
   - Gate: no more than 20% contain a wrong entity, a duplicate or a useless relation.
3. **Load seed data.** Load communes, sectors, buyers and companies, then re-run matching on existing articles.
   - Gate: the share of mentions linked to a verified node is measured.
4. **Sample tenders.** Collect 200 awarded construction tenders in Casablanca-Settat, and time 50 results from bid opening to publication.
   - Gate: at least 80% give a usable winner, amount and place: a commune, or the province when the works span it or no commune is named.
5. **Build the tender pipeline.** Load 12–24 months of history, then collect daily.
   - Gate: one week of daily runs without silent failures.
6. **Ship the MCP server.** Release the three first-priority tools locally in Claude Code, then the rest.
   - Gate: Claude answers “Where is building activity growing?” with a source for every claim.
7. **Run the benchmark.** Repeat the 30 questions with and without the server.
   - Gate: at least 20 wins.

After step 7, sort the failures. Missing data means pipeline work, wrong calls mean tool work, and skipped steps justify a LangGraph workflow.

## Risks and open questions

The largest risk is access to the tender portal, because the main advantage depends on it.

| Risk | Response |
| --- | --- |
| The portal’s terms may restrict scraping | Read the terms before building; ask the Treasury if unclear |
| The portal goes down, as it did [before November 2026](https://medias24.com/2026/11/09/portail-des-marches-publics-la-tgr-reactive-la-plateforme-et-reamenage-les-delais-1788945/) | Store raw copies and retry missed days |
| Wrong entity matches spread through the graph | Verified seed nodes, confidence scores, hand checks |
| Private investment coverage is patchy | Say so in answers; compare with investment centre totals |
| Old facts look current | Expiry rules and data dates in every answer |
| Publisher rights on scraped articles | Keep text internal; return facts and links only |
| Personal data in news | Public roles only; check duties under Law 09-08 |

**Open questions**

- [ ] Is the graph database FalkorDB?
- [ ] Does extraction output fixed types or free-form triples?
- [ ] Do the portal’s terms allow automated collection?
- [ ] Is MCP-first the final choice, and is the builder the first user?
- [ ] Will it run locally or on a server? Claude on the web needs an online server with authentication.

## Reading list

Read the first three before finalising the schema, the benchmark and the tools.

1. [TheyBuyForYou](https://www.semantic-web-journal.net/system/files/swj2797.pdf): an EU procurement knowledge graph, the closest existing project.
2. [When to use Graphs in RAG](https://arxiv.org/abs/2506.05690): when a graph helps and when it doesn’t.
3. [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents): guidance for the MCP tools.
4. [Zep and Graphiti](https://arxiv.org/abs/2501.13956): storing facts that change over time.
5. [LLM-empowered knowledge graph construction](https://arxiv.org/abs/2510.20345): a survey of schemas, extraction and fusion.
6. [ATOM](https://arxiv.org/abs/2510.22590): building temporal graphs from text.
7. [LLM Agents for Financial Knowledge Graphs](https://arxiv.org/abs/2611.33584): a recent survey close to this domain.
8. [Youtu-GraphRAG](https://arxiv.org/abs/2508.19855): agent-based graph retrieval.
9. [Global News Networks and Return Predictability](https://wp.lancs.ac.uk/fofi2026/files/2026/03/FoFI-2026-006-Amar-Soebhag.pdf): GDELT sentiment and stock returns.
