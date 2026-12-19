# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A knowledge graph stored in FalkorDB (a lightweight Redis-based graph database, queried with Cypher), built from two kinds of sources:

1. **Moroccan media** — live RSS feeds plus full-text scrapers (`Pipelines/rss`). The Wayback CDX harvest (`backfill/`) is dormant: not part of the active architecture, ignore it unless asked.
2. **GDELT 2.0 GKG** (`Pipelines/gdelt`) — live 15-minute files, filtered to Morocco, using GDELT's own tone/themes/people/orgs/locations (no LLM).

Articles are enriched by an LLM (sentiment, mentioned companies/sectors/people/events) and written to FalkorDB. The repo started as a BVC (Casablanca Stock Exchange) project; the BVC company list is kept only as a seed set of entities.

Keep the architecture minimal: no orchestrator, no relational DB, no dashboards until a concrete need appears.

## Directory Structure

```
.
├── Pipelines/                 # uv-managed Python project (3.12)
│   ├── config/rss_feeds.yaml  # feeds + LLM/analyzer settings
│   ├── config/gdelt.yaml      # GDELT base URL, lookback, Morocco filter
│   ├── data/companies.csv     # seed entities (ticker, company_name, secteur)
│   ├── db/db.py               # FalkorDB client helper + unique-constraint helper (env-configured)
│   ├── rss/
│   │   ├── pipeline.py        # entry point: fetch → store raw → analyze → store
│   │   ├── rss_fetcher.py     # feedparser fetcher + full-text scrapers (SCRAPERS dict)
│   │   ├── analyzer.py        # LLM analyzer (build_analyzer factory)
│   │   ├── models.py          # Pydantic models (Article sentiment, entities)
│   │   └── graph_loader.py    # schema constraints + write functions
│   ├── gdelt/
│   │   ├── pipeline.py        # entry point: discover files → filter → store
│   │   ├── fetcher.py         # 15-min file timestamps + download
│   │   ├── parser.py          # GKG row parser + Morocco filter
│   │   └── loader.py          # batched UNWIND/MERGE writes + :GdeltFile markers
│   └── Dockerfile             # runs rss.pipeline
├── backfill/                  # uv-managed project: Wayback CDX harvester (cdx-harvest CLI)
│   └── cdx_harvester/         # one module per outlet in domains/; output in backfill/data/ (gitignored)
└── services/docker-compose.yml  # local FalkorDB only
```

## Commands

```bash
# Local FalkorDB (needs FALKORDB_PASSWORD in the environment or a services/.env)
cd services && docker compose up -d      # localhost:6379 (client), http://localhost:3000 (browser UI)

# Live media pipeline (resumable: stored articles are skipped, unanalyzed ones are picked up)
cd Pipelines && uv run python -m rss.pipeline

# Live GDELT pipeline (resumable; --lookback-hours N to catch up)
cd Pipelines && uv run python -m gdelt.pipeline

# Dormant: historical harvest
cd backfill && uv run cdx-harvest index lematin && uv run cdx-harvest fetch lematin --max 1000
```

## Configuration

Set in `Pipelines/.env` (never commit):

| Variable             | Purpose                                              |
|----------------------|------------------------------------------------------|
| `FALKORDB_HOST`      | Defaults to `localhost`                              |
| `FALKORDB_PORT`      | Defaults to `6379`                                   |
| `FALKORDB_PASSWORD`  | Required                                             |
| `FALKORDB_GRAPH`     | Graph name, defaults to `knowledge_graph`            |
| `FALKORDB_SSL`       | `true` for managed instances that require TLS        |
| `OPENROUTER_API_KEY` | Required by the pipeline startup check               |

LLM endpoint/model are set under `llm:` in `config/rss_feeds.yaml` (currently a local Ollama endpoint; switch `base_url` to OpenRouter or another OpenAI-compatible API for cloud runs).

## Graph Schema

Managed by `rss/graph_loader.py` and `gdelt/loader.py`; unique constraints (range index + unique constraint, FalkorDB needs both) are created by `ensure_constraints()` on startup.

```
(:Feed {url, name, language})
(:Article {url, title, published_at, full_text, language, feed_url})
(:Company {ticker, name})
(:Sector {name})
(:SentimentScore {article_url, sentiment, score, confidence, reasoning, analyzed_at})
(:Person {normalized_name})  (:Event {fingerprint})   # LLM-extracted

(Feed)-[:PUBLISHED]->(Article)
(Article)-[:MENTIONS]->(Company | Sector)
(Article)-[:HAS_SENTIMENT]->(SentimentScore)
(Company)-[:BELONGS_TO]->(Sector)
```

GDELT adds (shares `:Article` and `:Person` with RSS; linked from `:Source`, not `:Feed`, so the LLM analyzer ignores them):

```
(:Source {domain})  (:Theme {code})  (:Location {id, name, country_code})
(:Organization {normalized_name})  (:GdeltFile {name})   # processed-file marker
(:Article) gains gdelt_tone, gdelt_positive, gdelt_negative, gdelt_polarity, word_count

(Source)-[:PUBLISHED]->(Article)
(Article)-[:HAS_THEME]->(Theme)
(Article)-[:MENTIONS_LOCATION]->(Location)
(Article)-[:MENTIONS_PERSON]->(Person)
(Article)-[:MENTIONS_ORGANIZATION]->(Organization)
```

Also from the RSS analyzer: `(Article)-[:COVERS]->(Event)-[:INVOLVES]->(Company)`.

Person links (to articles and companies) are in `store_*` functions in `graph_loader.py`; check there for exact relationship names.

## Extending

- **Add a feed:** append to `config/rss_feeds.yaml`. For full-text, register a `(url, timeout) -> str` function in `SCRAPERS` in `rss/rss_fetcher.py` and set `scraper: <key>`.
- **Add an analyzer:** class with `analyze(article)`, add a branch in `build_analyzer()` in `rss/analyzer.py`, set `llm.analyzer`.
- **Add a harvested outlet:** new module in `backfill/cdx_harvester/domains/`, registered in its `__init__.py`.
- **Add a source:** create a sibling package (as `gdelt/` was done) under `Pipelines/` (e.g. `gdelt/`) with a fetcher that yields the shared `Article`-shaped records and reuses `db.db` and the loader functions. Add it to `packages` in `pyproject.toml`. Use MERGE on a stable key (URL / GDELT global event or document ID) so reruns are idempotent. GDELT uses FIPS country codes (Morocco = `MO`); filters live in `config/gdelt.yaml`.

## Cloud Deployment (future)

Nothing is deployed yet; design choices should keep these paths open:

- **Config via environment only.** All endpoints/credentials come from env vars (12-factor). Do not hardcode hosts or read local-only paths; `services/` credentials must come from `FALKORDB_PASSWORD`, never literals.
- **FalkorDB:** target is FalkorDB Cloud or a container (single instance with a persistent volume at `/var/lib/falkordb/data`). Set `FALKORDB_HOST`/`FALKORDB_PORT`/`FALKORDB_PASSWORD` and `FALKORDB_SSL=true`; `db/db.py` reads them. Multiple jobs may write concurrently; all writes are idempotent MERGEs. FalkorDB implements a subset of Cypher, so test new queries against it, not Neo4j docs.
- **Compute:** pipelines are stateless, resumable batch jobs, so they fit scheduled container jobs (e.g. Cloud Run Jobs, AWS ECS/Fargate scheduled tasks, Kubernetes CronJob) triggered by a cloud scheduler. `Pipelines/Dockerfile` is the deployable image; keep it the single entry point per job. Do not add a long-running orchestrator (Airflow was removed) unless dependencies between jobs justify it.
- **Secrets:** use the cloud secret manager injected as env vars; `.env` is local only.
- **Raw/historical data:** `backfill/data/` (HTML archives, parquet indexes) is local and gitignored; move it to object storage (S3/GCS) when running in the cloud and keep the harvester's read/write paths behind a small abstraction.
- **LLM:** use an OpenAI-compatible hosted API (OpenRouter etc.) rather than local Ollama.
- **Observability:** log to stdout (collected by the platform). Idempotent MERGE writes make retries safe.
- **CI/CD:** build the image from `Pipelines/` on merge; none exists yet.
