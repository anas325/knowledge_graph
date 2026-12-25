# Data dictionary

What every stored table, field, file and graph element means, where it comes from and how to read it.
**Update this file in the same change** that adds, removes or changes the meaning of any of them (rule in
`CLAUDE.md`). `Pipelines/db/schema.sql` and the loaders are the source of truth for types; if they disagree with
this file, this file is wrong.

Current row counts and freshness are on the monitor (`uv run python -m monitor.server`), not here, because they
would go stale. Prompt versions and their measured quality are in `docs/journal/tender-extraction-metrics.md`.

## Catalog

| Dataset | Stored in | Source | Written by | Kind |
| --- | --- | --- | --- | --- |
| [News articles](#raw_articles) | `raw_articles` | RSS feeds and full-text scrapers (`config/rss_feeds.yaml`) | `rss.pipeline` | raw |
| [GDELT rows](#gdelt_gkg_raw) | `gdelt_gkg_raw` | GDELT 2.0 GKG, filtered to Morocco | `gdelt.pipeline` | raw |
| [GDELT files done](#gdelt_files) | `gdelt_files` | - | `gdelt.pipeline` | state |
| [Award results](#tender_notices_raw) | `tender_notices_raw` | Tender portal, final results | `tenders.pipeline` | raw |
| [Award collector runs](#tender_collect_runs) | `tender_collect_runs` | - | `tenders.pipeline` | state |
| [Result files](#tender_documents_raw) | `tender_documents_raw` | Tender portal, files attached to a result | `tenders.pipeline` | raw |
| [Text of result files](#tender_document_text) | `tender_document_text` | OCR or PDF/Word text of those files | `tenders.ocr` | derived |
| [Award facts](#tender_extractions) | `tender_extractions` | LLM reading of that text | `tenders.extract` | derived |
| [Open notices](#tender_open_raw) | `tender_open_raw` | Tender portal, consultations still open for bids | `tenders.upcoming` | raw |
| [When open notices were listed](#tender_open_seen) | `tender_open_seen` | - | `tenders.upcoming` | state |
| [Buyers' plans, list](#tender_plans_raw) | `tender_plans_raw` | Tender portal, multi-year purchase plans | `tenders.upcoming --plans` | raw |
| [Buyers' plans, files](#tender_plan_files_raw) | `tender_plan_files_raw` | The plan files of the region's buyers | `tenders.upcoming --plans` | raw |
| [Plan tables](#tender_plan_tables) | `tender_plan_tables` | The plan files | `tenders.plan_tables` | derived |
| [Planned contracts](#tender_plan_items) | `tender_plan_items` | The plan tables | `tenders.plan_items` | derived |
| [Census](#census_population) | `census_population` | `seed/communes.csv` | `seed.load` | seed |
| [Communes](#seedcommunescsv) | `seed/communes.csv` | HCP 2024 census, legal population | `seed.build_communes` | seed |
| [Place aliases](#seedplace_aliasescsv), [facilities](#seedfacility_aliasescsv) | `seed/*_aliases.csv` | Entered by hand | by hand | seed |
| [Graph](#graph-falkordb) | FalkorDB | The above | `rss`, `gdelt`, `seed.load` | derived |

**Kinds.** *Raw*: as published, append-only (a trigger rejects updates). *Derived*: computed from raw, also
append-only, one row per engine or prompt version. *State*: pipeline bookkeeping, may be updated.
*Seed*: reference data; the CSV files in Git are the original.

## Conventions

- **Times** are `timestamptz`, stored in UTC. Dates printed by the portal are Morocco time and have no time zone.
- **Amounts** are Moroccan dirhams (MAD) in full, not thousands or millions. Awards include tax when
  `amount_includes_tax` is true; buyers' estimates on open notices include tax.
- **Portal key.** `org_acronyme` (portal code of the organisation, e.g. `g3h`) + `ref_consultation` (announcement
  number) identify an announcement. A result has a **different** `ref_consultation` from the consultation it
  concludes; what they share is the organisation and the buyer's own reference on the page.
- **`org_acronyme` is not one buyer:** many services share a code (`g3h` covers several governors and
  companies). Use the buyer's name.
- **Place code** (`code`, `:Commune {id}`) is the HCP geographic code. **Company key** is
  `common.names.normalize_name`: no accents, lowercase, single spaces.
- **Personal data.** Portal detail pages can print a buyer's contact person with email and phone. They stay inside
  the raw HTML and are never parsed, extracted or loaded into the graph.

## PostgreSQL: news

### raw_articles

One row per article. Links to the graph by `url` = `:Article {url}`.

| Column | Meaning |
| --- | --- |
| `url` | Article address; primary key |
| `feed_name`, `feed_url` | The feed it came from |
| `title`, `published_at` | As given by the feed |
| `language` | Language set for the feed |
| `full_text` | Scraped full text where the feed has a scraper, otherwise what the feed gives |
| `fetched_at` | When we stored it |

### gdelt_gkg_raw

One row per GDELT record that passed the Morocco filter.

| Column | Meaning |
| --- | --- |
| `record_id` | GDELT's GKGRECORDID; primary key |
| `url` | Article address = `:Article {url}` |
| `file_name` | The 15-minute file it came from |
| `raw_row` | Every GKG column as published, as a text array |
| `fetched_at` | When we stored it |

### gdelt_files

State: which 15-minute files are done.

| Column | Meaning |
| --- | --- |
| `name` | File name; primary key |
| `kept`, `total` | Rows that passed the Morocco filter, and rows in the file |
| `processed_at` | When it was processed |

## PostgreSQL: tender results

Scope: final results (*résultat définitif*) for works (*Travaux*) in Casablanca-Settat.

### tender_notices_raw

One row per announced result.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation` | Portal key; primary key |
| `announce_type` | Portal search type; 4 = final result |
| `list_html` | The card in the search results, as served: reference, object, buyer, procedure, place of execution |
| `detail_html` | The detail page, as served; holds the publication date (*Date de mise en ligne*) |
| `fetched_at` | When we stored it |

Read with `parse_list_page("<div>" + list_html + "</div>")` and `parse_detail(detail_html)` in `tenders/parser.py`.
The place of execution is at province level and is sometimes wrong. Some buyers use older labels ("Province de Berrechid"); the
HTML keeps them, and `tenders/parser.py` gives them their current name when read. A few results are published twice.

### tender_collect_runs

State: one row per run of the award collector, written once its list of results is complete. The monitor uses it for progress.

| Column | Meaning |
| --- | --- |
| `id` | Primary key |
| `started_at` | When the run began fetching |
| `on_display` | Results the portal said it displays; empty if it gave no total |
| `to_fetch` | Results not stored yet at that moment |
| `failed` | Results that failed, left for the next run |
| `finished_at` | When it ended; empty while running, or if it was cut short |

### tender_documents_raw

Files attached to a result, usually a scanned PDF.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `id_avis` | Portal organisation and file number; primary key |
| `ref_consultation` | The result it belongs to |
| `file_name`, `content`, `sha256` | Name as served, the bytes, and their hash |
| `fetched_at` | When we stored it |

### tender_document_text

Text of those files, one row per page and engine. Read it through the view **`tender_document_text_best`** (same
columns), which keeps one row per page and prefers cell-by-cell, then upright, then newest text.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `id_avis` | The file |
| `member` | File inside a zip; empty for the document itself |
| `page` | Page number, from 1 |
| `engine` | How it was read: `pdf-text`, `docx-text` or `tesseract <version> fra+ara 300dpi`; `cells` = tables also read cell by cell (`v2` = second version), `rotN` = page turned upright |
| `text` | The text; `[TABLE ROW] header: value \| ...` lines come first when tables were read |
| `created_at` | When it was read |

### tender_extractions

What the LLM read from a result, one row per result, model and prompt version. **Read lots through
`tenders.extract.settled_lots()`**, never straight from the JSON: it applies today's name cleaning and turns
"awarded" with no winner and no amount into "unclear".

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation`, `model`, `prompt_version` | Primary key. The current version is `PROMPT_VERSION` in `tenders/extract.py` |
| `result` | JSON, fields below |
| `created_at` | When it was extracted |

`result`, whole notice:

| Field | Meaning |
| --- | --- |
| `is_award_result` | The text is a final result notice (LLM judgement) |
| `is_construction_works` | The contract is building or civil works (LLM judgement; the portal's *Travaux* also holds some equipment) |
| `locality` | Place of the works as written, below province level; null if none is named |
| `locality_grounded` | That place is found in the text |
| `locality_below_province` | It is found and is not just the portal's province |
| `lots` | One entry per lot |

`result.lots[]`:

| Field | Meaning |
| --- | --- |
| `lot` | Lot number or label |
| `outcome` | `awarded`, `unsuccessful` (*infructueux*), `cancelled` or `unclear` |
| `winner` | Clean company name; may be a joint bid (*groupement*) of several companies |
| `winner_printed` | The name as the model read it (from `award-v9` on) |
| `amount_mad` | Winning offer in MAD; the **maximum** when the contract has a minimum and a maximum |
| `amount_min_mad` | The minimum, for those contracts only |
| `amount_other_currency` | Amount and currency when it is not in dirhams |
| `amount_includes_tax` | True if stated TTC |
| `opening_date` | Bid opening date, DD/MM/YYYY |
| `winner_grounded`, `amount_grounded`, `amount_min_grounded`, `opening_grounded` | The value is found in the text. This does not prove the OCR read it right |
| `amount_readings_agree` | False = the two readings (table cells, whole page) do not both contain the amount: check the scan. Null = no table reading to compare |

The amount is the winning bid, not money paid. The matched commune is not stored: `seed.match.match_commune()`
computes it on read.

## PostgreSQL: what is coming next

Scope: works still open for bids in Casablanca-Settat, and the purchase plans of the region's buyers plus the
national builders listed under `plans:` in `config/tenders.yaml`.

### tender_open_raw

One row per **version** of an open consultation: a changed deadline or estimate adds a row, and the newest one is
current.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation`, `fingerprint` | Primary key; `fingerprint` is a hash of the card's visible text |
| `list_html` | The card: reference, object, buyer, place, deadline, estimate, deposit |
| `detail_html` | The detail page |
| `lots_html` | The lots popup, for notices split into lots; otherwise null |
| `fetched_at` | When we stored this version |

Read through `tenders.upcoming.open_notices()`, which keeps the notices in the latest listing whose deadline has
not passed. Its fields:

| Field | Meaning |
| --- | --- |
| `card` | Reference, object, buyer, procedure and place of execution |
| `deadline` | Last moment to bid, Morocco time |
| `estimate_mad` | Buyer's estimate, tax included; for split notices the sum of the works lots; null if none is given |
| `lots` | Title, category and estimate of each lot |
| `place` | Commune or province matched from the title, buyer and portal place |
| `versions` | How many versions are stored |

The tender file itself (*DCE*) is not collected: the portal asks for the downloader's identity.

### tender_open_seen

State: when each open consultation was on the list. Updated only after the whole list was read, so a notice whose
`last_seen` is older than the latest listing, with its deadline still ahead, was withdrawn.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation` | Primary key |
| `first_seen`, `last_seen` | First and latest complete listing it appeared in |

### tender_plans_raw

One row per plan on the portal's list, **for the whole country**.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `plan_id` | Portal organisation and file number; primary key |
| `year` | Year it is listed under; a plan may cover the next two years as well |
| `buyer` | As listed, e.g. `RCO / CUS - Commune urbaine de SETTAT`; the first code is the ministry or old region |
| `list_html` | The table row, as served, with the publication date |
| `fetched_at` | When we stored it |

The portal lists one file per buyer and year. That file can be an amendment holding only the changed lines, so a
stored plan is **not necessarily the buyer's full plan**.

### tender_plan_files_raw

The plan files of the buyers chosen by `tenders.upcoming.in_region()`.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `plan_id` | Primary key; same as `tender_plans_raw` |
| `file_name`, `content`, `sha256` | Name as served, the bytes (PDF, Word, Excel or zip), and their hash |
| `fetched_at` | When we stored it |

### tender_plan_tables

Each plan file read into text and tables, one row per page or Excel sheet and version.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `plan_id`, `member`, `page`, `version` | Primary key. `member` is the file inside a zip, empty otherwise; `version` is `VERSION` in `plan_tables.py` |
| `engine` | How it was read: `docx`, `openpyxl` (Excel), `xlrd` (old Excel), `pdfplumber` (PDF with text), `tesseract` (scan) |
| `blocks` | JSON list in reading order: `{"text": "..."}` for text outside tables, `{"table": [[cell, ...], ...]}` for a table. A `null` cell belongs to a merged cell above it or to its left |
| `created_at` | When it was read |

The text can include contact details of public officials, as printed. They are not copied any further.

### tender_plan_items

One row per planned contract, read from the tables by rules (no LLM). A plan is an **intention**: a contract listed
here may never be published, and one already published is not marked as such.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `plan_id`, `version`, `item` | Primary key. `item` is the order in the file; `version` is `VERSION` in `plan_items.py` |
| `member`, `page`, `engine` | Where it was read, as in `tender_plan_tables`. With `tesseract`, words and digits can be misread |
| `budget_year` | From the heading above the table. Null when the plan does not separate its later years |
| `category` | `travaux` (works), `fournitures` (supplies) or `services` (includes studies); null when no heading says |
| `section` | Project the contract belongs to, when the plan names one. Contact details are never kept |
| `object`, `nature`, `place`, `procedure` | As printed. `place` can be a building or a department. The commune is not stored: `tenders/plan_places.py` works it out from buyer, place, project and object when read |
| `estimate_text`, `estimate`, `estimate_label` | Cell as printed; amount in MAD; column title. Thousands (*Kdhs*) and millions (*MDH*), stated in the cell or the title, are converted. Null amount when the cell holds several amounts, is unreadable or is under 1,000. Tax is stated only if the text or the title says HT or TTC |
| `period_text`, `month_from`, `month_to`, `period_label` | Cell as printed; first and last month (`YYYY-MM`); column title. The title matters: it can be the month of publication, launch **or bid opening** |
| `reserved_text` | Whether it is reserved for small firms, as printed |
| `created_at` | When it was read |

Years 2 and 3 of a plan normally give only object and place. When a zip holds the same plan twice (Word and scan,
French and Arabic), only the more reliable copy gives rows.

**Link to the notice that followed.** Not stored: `tenders.plan_links.plan_links()` works it out when read, one result
per stored award or open notice.

| Field | Meaning |
| --- | --- |
| `outcome` | `clear` or `likely` (linked); `no match` (the buyer's plan has works, none fits); `plan in Arabic` and `plan names no works` (the plan could not match); `no plan` (we hold none for this buyer) |
| `items` | The planned contracts: several when the plan repeats the same line, e.g. one per lot |
| `score`, `how` | Likeness of the two titles, and the evidence: same road and kilometres, same lot, same amount, amounts far apart |

Several notices can share a planned contract (lots, or a tender launched again). A planned contract without a link is
**not** proof that it was never published: we hold only a sample of results.

## Reference data

### census_population

One row per HCP code and census year. Links to the graph by `code` = `:Commune {id}`.

| Column | Meaning |
| --- | --- |
| `code`, `census_year` | Primary key |
| `name` | Name in the census |
| `population`, `moroccans`, `foreigners`, `households` | Legal population figures |
| `source` | Publication they come from |
| `loaded_at` | When we loaded it |

### seed/communes.csv

Every commune, préfecture d'arrondissements and arrondissement in Morocco.

| Column | Meaning |
| --- | --- |
| `code` | HCP geographic code |
| `name`, `name_ar` | French and Arabic names |
| `kind` | `commune`, `prefecture_arrondissements` or `arrondissement` |
| `parent_code` | The level above, for the parts of a city; empty for communes |
| `province_code`, `province`, `region_code`, `region` | Province and region; Casablanca-Settat is region `6` |
| `population`, `moroccans`, `foreigners`, `households`, `census_year` | Census figures. City totals include their arrondissements, so do not add levels together |

### seed/place_aliases.csv

Districts and old names below commune level.

| Column | Meaning |
| --- | --- |
| `place`, `province` | The name, and the province in which it applies |
| `code` | HCP code it belongs to |
| `note` | Why |

### seed/facility_aliases.csv

Known facilities, checked by hand.

| Column | Meaning |
| --- | --- |
| `facility` | Words that must appear in the text, e.g. `grand stade` |
| `buyer` | Words that must appear in the buyer's name; empty = any buyer |
| `province` | Portal province in which it applies |
| `code` | HCP code of its commune |
| `confidence` | `high` or `medium` |
| `source` | Evidence, with links |

### docs/journal/2026-12-23-unseen-notices-readings.csv

60 results read by hand from the scans, used by `tenders.check`.

| Column | Meaning |
| --- | --- |
| `ref_consultation` | The result |
| `winner`, `amount_mad`, `place` | What the scan says; empty when nothing was awarded |

## Graph (FalkorDB)

Holds entities and relations, no article text. Tenders, buyers and plans are not loaded yet.

| Node | Key | Properties |
| --- | --- | --- |
| `:Feed` | `url` | `name`, `language` |
| `:Source` | `domain` | GDELT's source website |
| `:Article` | `url` | `title`, `published_at`, `language`, `feed_url` (RSS); `analyzed_at` = when the LLM read it; `gkg_record_id`, `gdelt_tone`, `gdelt_positive`, `gdelt_negative`, `gdelt_polarity`, `word_count` (GDELT) |
| `:Company` | `normalized_name` | `name`, `status` (always `candidate`: not verified), `first_seen`, `last_seen` |
| `:Person` | `normalized_name` | `name`, `role`; people in public business or government roles only |
| `:Commune` | `id` (HCP code) | `name`, `name_ar`, `kind`, `province_code`, `province`, `region_code`, `region`, `verified` (always true), `source` |

| Relation | Meaning | Properties |
| --- | --- | --- |
| `(:Feed)-[:PUBLISHED]->(:Article)` | Came from this feed | - |
| `(:Source)-[:PUBLISHED]->(:Article)` | Came from this website, via GDELT | - |
| `(:Article)-[:MENTIONS]->(:Company)` | The article names the company | `extracted_by` (`llm` or `gdelt`), `extracted_at`, `confidence` (LLM only) |
| `(:Article)-[:MENTIONS_PERSON]->(:Person)` | The article names the person | `extracted_at` |
| `(:Commune)-[:PART_OF]->(:Commune)` | Arrondissement to préfecture d'arrondissements to city | - |

A label or property appears in the graph only once its pipeline has written it.
