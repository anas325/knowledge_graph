# Data dictionary

For a one-page view of how the data is stored, see [data-overview.md](data-overview.md).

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
| [LLM on projects](#tender_project_judgements) | `tender_project_judgements` | LLM reading of titles without a major project | `tenders.project_judge` | derived |
| [Daily run steps](#pipeline_runs) | `pipeline_runs` | - | `tenders.daily` | state |
| [Result files](#tender_documents_raw) | `tender_documents_raw` | Tender portal, files attached to a result | `tenders.pipeline` | raw |
| [Text of result files](#tender_document_text) | `tender_document_text` | OCR or PDF/Word text of those files | `tenders.ocr` | derived |
| [Award facts](#tender_extractions) | `tender_extractions` | LLM reading of that text | `tenders.extract` | derived |
| [Clean awards](#silver-clean-awards) | `silver.*` (7 tables) | Award results, their text and facts, plus the correction files | `silver.build` | silver |
| [Clean open notices and plans](#silver-open-notices-and-plans) | `silver.*` (6 tables) | Open notices, planned contracts, plus the correction files | `silver.build` | silver |
| [Clean bid openings](#silver-bid-openings) | `silver.*` (4 tables) | Bid-opening extracts and what the LLM read in them | `silver.build` | silver |
| [Types of works](#silverwork_types) | `silver.work_types` | Words of the titles in the clean tables | `silver.build` | silver |
| [Projects and their tenders](#silverprojects-silverproject_links) | `silver.projects`, `silver.project_links` | `seed/projects.csv`, titles and plan links, plus the decisions file | `silver.build` | silver |
| [Bid openings](#tender_openings_raw) | `tender_openings_raw`, `tender_opening_files_raw` | Tender portal, extracts of bid-opening minutes | `tenders.openings` | raw |
| [Text of bid openings](#tender_opening_text) | `tender_opening_text` | OCR or PDF/Word text of those files | `tenders.ocr --openings` | derived |
| [Bidders and prices](#tender_opening_extractions) | `tender_opening_extractions` | LLM reading of that text, checked by rules | `tenders.openings_extract` | derived |
| [Open notices](#tender_open_raw) | `tender_open_raw` | Tender portal, consultations still open for bids | `tenders.upcoming` | raw |
| [When open notices were listed](#tender_open_seen) | `tender_open_seen` | - | `tenders.upcoming` | state |
| [Buyers' plans, list](#tender_plans_raw) | `tender_plans_raw` | Tender portal, multi-year purchase plans | `tenders.upcoming --plans` | raw |
| [Buyers' plans, files](#tender_plan_files_raw) | `tender_plan_files_raw` | The plan files of the region's buyers | `tenders.upcoming --plans` | raw |
| [Plans, when listed](#tender_plans_seen) | `tender_plans_seen` | The portal's list of plans | `tenders.upcoming --plans` | state |
| [Plan tables](#tender_plan_tables) | `tender_plan_tables` | The plan files | `tenders.plan_tables` | derived |
| [Planned contracts](#tender_plan_items) | `tender_plan_items` | The plan tables | `tenders.plan_items` | derived |
| [Census](#census_population) | `census_population` | `seed/communes.csv` | `seed.load` | seed |
| [Communes](#seedcommunescsv) | `seed/communes.csv` | HCP 2024 census, legal population | `seed.build_communes` | seed |
| [Place aliases](#seedplace_aliasescsv), [facilities](#seedfacility_aliasescsv) | `seed/*_aliases.csv` | Entered by hand | by hand | seed |
| [List of types of works](#seedsectorscsv) | `seed/sectors.csv` | Decided by hand | by hand | seed |
| [Major projects](#seedprojectscsv) | `seed/projects.csv` | Portal notices and press, entered by hand | by hand | seed |
| [Award corrections](#seedaward_correctionscsv), [company aliases](#seedcompany_aliasescsv), [plan corrections](#seedplan_correctionscsv), [plan links](#seedplan_link_decisionscsv), [project links](#seedproject_link_decisionscsv) | `seed/award_corrections.csv`, `seed/company_aliases.csv`, `seed/plan_corrections.csv`, `seed/plan_link_decisions.csv`, `seed/project_link_decisions.csv` | Read on the scans; decided by hand | by hand | seed |
| [Graph](#graph-falkordb) | FalkorDB | The above | `rss`, `gdelt`, `seed.load`, `silver.graph` | derived |

**Kinds.** *Raw*: as published, append-only (a trigger rejects updates). *Derived*: computed from raw, also
append-only, one row per engine or prompt version. *State*: pipeline bookkeeping, may be updated.
*Seed*: reference data; the CSV files in Git are the original.
*Silver*: cleaned and linked, rebuilt whole on every run, so never edit its rows. The raw and derived award tables are its **bronze** layer.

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

### pipeline_runs

State: one row per step of each daily run (`tenders.daily`).

| Column | Meaning |
| --- | --- |
| `run_at` | Start of the whole run; the same for all its steps |
| `step`, `started_at`, `finished_at`, `attempts` | The step, its times, and how often it was tried |
| `status` | `ok`, `failed`, or `skipped` (the graph, when silver was not rebuilt) |
| `problem` | Why it failed |
| `output` | Last 4,000 characters the command printed |

### tender_documents_raw

Files attached to a result, usually a scanned PDF.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `id_avis` | Portal organisation and file number; primary key |
| `ref_consultation` | The result it belongs to |
| `file_name`, `content`, `sha256` | Name as served, the bytes, and their hash |
| `fetched_at` | When we stored it |

### tender_openings_raw

Extracts of bid-opening minutes (*extraits de PV*) for works in the region, one row each. The files usually list every bidder, their prices, who was
eliminated and who was chosen. **The choice is provisional**; the final award is the result notice.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation` | Portal organisation and number of the extract; primary key. Not the number of the tender or of its result: match on buyer, reference and title |
| `list_html`, `detail_html` | Search card and detail page as served |
| `fetched_at` | When we stored it |

### tender_opening_files_raw

Files attached to an extract: PDFs with text or scanned, a few photos, Word files and zips. Some extracts carry the same file twice.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `id_avis` | Portal organisation and file number; primary key |
| `ref_consultation` | The extract it belongs to |
| `file_name`, `content`, `sha256`, `fetched_at` | As in `tender_documents_raw` |

### tender_opening_text

Text of those files, one row per page and engine, with the columns of `tender_document_text`. Read it through the view `tender_opening_text_best`.

### tender_opening_extractions

What the LLM read in an extract, one row per extract, model and prompt version. Measured on 56 extracts read by eye. Use [the silver tables](#silver-bid-openings), which keep only the lots that pass every check; the graph has them as `BID_ON`.
Key: `org_acronyme`, `ref_consultation`, `model`, `prompt_version`; `created_at`. Fields of `result`:

| Field | Meaning |
| --- | --- |
| `opening_date`, `opening_grounded` | Date the bids were opened, as answered; whether the text has it |
| `received` | Companies in the list of bids received |
| `lots[].lot`, `lots[].outcome` | Lot number (`1` for a single lot); `chosen`, `unsuccessful`, `cancelled`, `unclear` |
| `lots[].price_basis` | `TTC` (with tax) or `HT` (without); null if the text does not say (before v6: sometimes a guess) |
| `lots[].estimate`, `lots[].reference_price` | The buyer's estimate and the reference price in MAD, only when printed |
| `lots[].bids[]` | `bidder`; `price_offered` and `price_checked` (after the committee's check) in MAD; `status`: `chosen`, `eliminated`, `not_chosen`. On the winner also `price_as_winner` (price beside its name) and `named_as_winner` (its other name, when the price linked the two) |
| `lots[].problems` | What the checks found wrong; a lot is usable only when this, `unused_prices` and `lines_ignored` are all empty |
| `unused_prices` | Prices in the text that the answer does not use: maybe a missed bidder |
| `lines_ignored` | Lines of the answer that fit no lot |
| `answer` | The raw answer of the LLM (from v7). Read results through `openings_extract._stored()`, which applies the current rules to it |

Rows of versions `opening-v1` to `opening-v6` are trials or replaced; v1 has a different, unreliable shape.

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

## Silver: clean awards

Written by `silver.build` in the PostgreSQL schema `silver`, from the bronze award tables and two hand-kept CSVs. Use these tables
for totals and links, not `tender_extractions`: they correct amounts and winners and count a tender published twice once.
Column types are in `db/schema.sql`.

**Adding up amounts.** Sum `silver.lots.amount_mad` where `outcome = 'awarded'`. Do not sum over `lot_winners`: in a joint bid every
member shows the whole lot. State whether `single_reading` amounts are included.

### silver.tenders

One row per tender, after merging repeat publications (same organisation, buyer and reference, nearly the same title with the same
numbers, no conflicting winner).

| Column | Meaning |
| --- | --- |
| `tender_id` | `org_acronyme:` + the lowest `ref_consultation` of its publications |
| `buyer_id` | -> `silver.buyers` |
| `reference`, `title`, `procedure` | The buyer's reference, full title and procedure, from the portal |
| `outcome` | `awarded` (at least one lot), `unsuccessful`, `cancelled`, `unclear`, or `not_extracted` (no extraction yet, or no readable text) |
| `is_construction` | LLM judgement |
| `opening_date` | Bid opening, only when found in the text; dropped when after publication or more than three years before it |
| `first_published`, `last_published` | Portal dates of its publications |
| `place_code`, `place_name` | HCP code and name of the commune or province |
| `place_level` | `commune`, `arrondissement`, `prefecture_arrondissements` or `province`; otherwise why there is no code: `none`, `multi_place`, `region`, `province_only`, `outside_region`, `unmatched` |
| `place_how` | Evidence (`seed.match`). Filter on it to leave out places known only from the portal |
| `place_printed` | The place as read in the notice |

### silver.tender_notices

One row per portal notice: `org_acronyme` + `ref_consultation` -> `tender_id`, with `published_at`. `is_source` marks the publication
whose lots, place and dates are used: the latest one that was extracted.

### silver.lots

| Column | Meaning |
| --- | --- |
| `tender_id`, `lot_no` | Tender, and position of the lot in the notice (from 1; not the printed lot number) |
| `lot_label` | Lot as printed |
| `outcome` | `awarded`, `unsuccessful`, `cancelled`, `unclear` |
| `amount_mad` | Amount to use; empty when rejected or missing. The maximum of a min/max contract |
| `amount_min_mad`, `includes_tax`, `amount_other_currency` | As in `tender_extractions` |
| `amount_status` | How far to trust it, see below. Empty when not awarded |
| `amount_rule` | The rule behind the status |
| `amount_bronze` | The amount as extracted, before any rule |

| `amount_status` | `amount_rule` |
| --- | --- |
| `confirmed` | `read_on_scan`, `read_on_scan_of_repeat` (read by hand), `both_readings`, `same_in_repeat_publication` |
| `single_reading` | `one_of_two_readings`, `no_table_to_compare`, `arabic_order` (digit groups put back in order), `publications_disagree` (latest used), `from_repeat_publication` |
| `rejected` | `not_in_text`, `made_from_date`, `digit_groups_unclear` (may be 100 times too large), `too_small` (under 10,000 MAD), `too_large_for_one_reading` (over 1 billion MAD) |
| `missing` | `not_read`, `other_currency` |

### silver.lot_winners

One row per winner of a lot; several for a joint bid.

| Column | Meaning |
| --- | --- |
| `tender_id`, `lot_no`, `member_no` | Lot, and the member's position |
| `company_id` | -> `silver.companies` |
| `is_group`, `group_size` | Joint bid, and its number of members. Size 1 with `is_group` = members not separated |
| `name`, `winner_printed` | This member's name, and the whole winner cell as read by the model, also when corrected |
| `winner_rule` | `extracted` (read by the model) or `read_on_scan` (read by hand, from `seed/award_corrections.csv`) |

### silver.companies, silver.company_names

Winners of awards and, since 31 December 2026, bidders in bid openings: a row here is not proof of an award, use `lot_winners`.

| Column | Meaning |
| --- | --- |
| `company_id` | The name in lower case without legal form, "Société"/"Sté", "L'" before "Etablissement", a trailing town or short name in brackets, spaces and marks. It changes when an alias is approved, so do not store it elsewhere |
| `companies.name` | Most frequent spelling |
| `companies.status` | `candidate`: not yet matched to a verified company |
| `company_names.name`, `how` | Each spelling seen, and why it belongs to the company: `same_key` or `approved_alias` |

### silver.buyers

Shared by awards, open notices, plans and bid openings.

| Column | Meaning |
| --- | --- |
| `buyer_id` | `org_acronyme:` + normalised name, because one portal code can cover several buyers |
| `name` | As printed on the portal |
| `commune_code` | HCP code when the buyer is itself a commune or arrondissement |

## Silver: open notices and plans

Written by `silver.build` with the awards, in one transaction. Rules only, no LLM.

**Adding up plans.** Sum `planned_contracts.estimate_mad` where `issue IS NULL AND valid_to IS NULL` (older versions are kept too). Choose `category` and `year`, and leave out
`place_level` `outside_region` and `national` for the region. Most lines have no estimate, so a sum is a lower bound.

### silver.open_notices

One row per consultation, from its newest version.

| Column | Meaning |
| --- | --- |
| `notice_id` | `org_acronyme:ref_consultation` |
| `buyer_id` | -> `silver.buyers` |
| `reference`, `title`, `procedure`, `published_at` | From the portal |
| `status` | At the latest complete listing: `open`, `closed` (deadline passed), `withdrawn` (gone before its deadline) |
| `deadline`, `first_deadline` | Latest and first deadline seen, Morocco time; they differ when the buyer moved it |
| `estimate_mad`, `estimate_rule` | Buyer's estimate, tax included; from the `notice` or the `sum_of_lots` |
| `place_*` | As in `silver.tenders` |
| `tender_id` | -> `silver.tenders`, once its result is published |
| `first_seen`, `last_seen` | When our collector listed it |
| `small_firms` | Reserved for small firms, cooperatives and auto-entrepreneurs: the consultation page's yes/no field, newest version; empty = no field or left blank |

`silver.open_lots`: one row per lot of a notice (`notice_id`, `lot_no`, `title`, `category`, `estimate_mad`).

### silver.plans

| Column | Meaning |
| --- | --- |
| `plan_key` | `org_acronyme:plan_id` |
| `buyer_id`, `year`, `published_at`, `file_name` | From the portal's list |
| `status` | `read`, `no_lines` (nothing recognised), `not_read` (file kind not supported) |
| `lines` | Lines read |
| `pages_unread` | Pages with a table of five rows or more that gave no line. Lines can also be missing on pages that gave some |
| `first_seen`, `last_seen`, `listed` | From `tender_plans_seen`; `listed`: still on the portal at the latest listing |
| `version_no`, `replaces` | Version among those we hold, and the `plan_key` of the one before (same buyer and year) |
| `replaces_how` | `whole` (repeats at least half of the old lines: the full plan again) or `changes` (only what is new or different); empty = replaces none, or not known |

### silver.planned_contracts

One row per line of a plan (all of `tender_plan_items`, current version of the rules), for every version of the plan.

| Column | Meaning |
| --- | --- |
| `planned_id` | `org_acronyme:plan_id:item` |
| `plan_key`, `buyer_id` | -> `silver.plans`, `silver.buyers` |
| `object`, `project` | What is planned; words cut at a line end are joined |
| `issue` | Leave the line out of counts: `unreadable` (OCR noise), `no_subject` ("Travaux" alone), `row_cut` (end of the line before), `repeated` (same contract on another line), `heading` (a heading of the page read as a line). Empty = usable |
| `category` | `travaux`, `fournitures`, `services` |
| `category_rule` | `own_words` (a study or purchase listed under works), `no_heading`, `by_hand`; empty = the plan's heading |
| `year`, `year_rule` | Year planned for; `year_in_period` when the line's own date contradicts the heading, `by_hand` |
| `month_from`, `month_to` | `YYYY-MM` |
| `month_rule` | `ocr_repaired`, `read_in_amount_column` |
| `month_kind` | What the date is: `launch`, `bid_opening`, `execution`; empty = not stated |
| `procedure` | `open`, `simplified`, `purchase_order`, `negotiated`, `architects`, `contest`, `agreement`, `several` |
| `small_firms` | Reserved for small firms and cooperatives; empty = not stated |
| `estimate_mad`, `estimate_text` | Estimate to use, and the cell as printed |
| `estimate_status` | `confirmed` (typed file, or read by hand), `single_reading` (scan), `rejected`, `missing` |
| `estimate_rule` | `by_hand`, `sum_of_lots`, `arabic_order`, `spacing_repaired`; why there is none: `unreadable`, `no_number`, `date_in_amount_column`, `printed_as_zero`, `price_per_month` |
| `place_*` | From `tenders/plan_places.py`; levels as in `silver.tenders`, plus `national` |
| `scanned` | Read by OCR |
| `valid_from`, `valid_to` | When the file was published, and when a newer file ended the line. Empty `valid_to` = in force |
| `end_reason` | `updated` (a newer file repeats the contract) or `dropped` (the newer file is the whole plan and leaves it out) |
| `previous_id`, `next_id` | The same contract in the version before and after |
| `changes` | What differs from the version before: `object`, `category`, `year`, `period`, `procedure`, `estimate`, `place`; empty list = nothing, null = no earlier version. On scans it can be an OCR difference |

### silver.plan_checks, silver.plan_links

`plan_checks` has one row per award and open notice: was it in its buyer's plan? `plan_links` gives the planned contracts
(several when the plan repeats the line, and a planned contract can have several notices when a tender is relaunched).

| Column | Meaning |
| --- | --- |
| `kind`, `notice_key` | `award` -> `silver.tenders.tender_id`; `open` -> `silver.open_notices.notice_id` |
| `year` | Year bids were opened, else of publication |
| `outcome` | See below |
| `score`, `how` | Share of the titles in common, and the evidence; `read by hand` for a decision in `seed/plan_link_decisions.csv` |

| `outcome` | Meaning |
| --- | --- |
| `clear`, `likely` | Linked. Use only `clear` in counts |
| `not_in_plan` | The plan was read and names works, but not this one. The line may also have been missed by OCR |
| `plan_in_arabic` | Not compared: the plan is in Arabic and the notice in French |
| `plan_names_no_works` | The plan we hold lists no works |
| `no_plan_for_year` | We hold only plans for later years |
| `no_plan` | We hold no plan of this buyer |

### silver.work_types

What kind of works a tender is: one row per item and type, by the words of the title (`silver/work_types.py`, no LLM). An item can have
several types, so do not add amounts across types. An item without a row has no known type.

| Column | Meaning |
| --- | --- |
| `kind`, `item_key` | `award` -> `silver.tenders.tender_id`; `open` -> `silver.open_notices.notice_id`; `planned` -> `silver.planned_contracts.planned_id` (usable lines that are works or have no category); `opening` -> `silver.openings.opening_id` |
| `sector` | -> `seed/sectors.csv` |
| `word` | The word of the title, without accents, that gave the type |

### silver.projects, silver.project_links

`projects` is `seed/projects.csv` with an empty status written `unknown`. Its `confidence` is that of the CSV line, and `budget_mad` is a press
figure: never add it to awards, nor a part's budget to that of the whole.

`project_links` says which tenders belong to which project (`silver/project_match.py`; no LLM ever links). A tender can have several projects, and a tender
without a row may still belong to a project that is not listed. Only the most precise projects are stored: add the tenders of the parts
(`projects.part_of`) to those of the whole, and count each tender once.

| Column | Meaning |
| --- | --- |
| `kind`, `item_key` | As in `silver.work_types`; also any planned contract that a notice is linked to |
| `project_id` | -> `silver.projects` |
| `outcome` | `clear`, or `likely` when the evidence is indirect |
| `how` | `read by hand` (`seed/project_link_decisions.csv`), `title`, `plan link` (its notice or planned contract names the project), `plan project` (only the project column of the plan names it) |
| `evidence` | The words that name the project, or the key of the linked notice or planned contract |

### tender_project_judgements

What an LLM says about a tender title without a major project and the projects it looks like (`tenders/project_judge.py`). One row per buyer,
title, project, model and prompt version. **Not used since 2026-12-30:** the step is out of the daily run
and no answer is read while `JUDGE_ON_LIST` in `silver/project_match.py` is off, because most `same` answers were wrong. When on, `same` puts the
tender on the review list; it is never a link. A planned contract repeated in several plans, or a notice with the same title, shares the answer.

| Column | Meaning |
| --- | --- |
| `buyer_id` | -> `silver.buyers`, without a foreign key: silver is rebuilt |
| `title` | The title asked about; for a planned contract, `project column // object` |
| `project_id` | -> `seed/projects.csv`; only the closest projects are asked about, so no row does not mean "different" |
| `model`, `prompt_version` | The current version is `JUDGE_PROMPT` in `silver/project_match.py`; only its answers are read, and only when `JUDGE_ON_LIST` is on |
| `answer` | `same`, `different` or `unsure` (stored, not listed) |
| `quote` | Words of the title given as evidence; not checked, may be empty |
| `created_at` | When it was asked |

## Silver: bid openings

Written by `silver.build` (`silver/openings.py`) from the extracts of bid-opening minutes: who bid, at what price, and the committee's choice.
**The choice is provisional**: the award is in `silver.lots`. Only lots that pass every check are kept, from the extracts collected so far, so these tables are a sample.

### silver.openings

One row per opening; the same file put online twice by a buyer counts once.

| Column | Meaning |
| --- | --- |
| `opening_id` | `org_acronyme:ref_consultation` of the extract. Not the number of the tender or of its result |
| `buyer_id`, `reference`, `title`, `procedure` | As in `silver.tenders` |
| `opening_date` | Date the bids were opened; empty when not found in the text |
| `published_at` | Date the extract was put online |
| `place_code`, `place_name`, `place_level`, `place_how`, `place_printed` | As in `silver.open_notices`: from the title, buyer and portal |
| `tender_id` | -> `silver.tenders`, its result: same buyer, reference and title. Empty when we do not hold it |
| `notice_id` | -> `silver.open_notices`, its call for bids, matched the same way |
| `lots_left_out` | Lots read that failed a check and are not in the tables below |

### silver.opening_lots

| Column | Meaning |
| --- | --- |
| `opening_id`, `lot_no`, `lot_label` | Position in the extract (not the `lot_no` of `silver.lots`), and the number as printed |
| `outcome` | `chosen` (provisional), `unsuccessful`, `cancelled` |
| `includes_tax` | Whether the prices include tax; empty when the text does not say |
| `estimate_mad`, `reference_price_mad` | The buyer's estimate and the reference price, only when printed |
| `bids` | Number of bids |

### silver.bids, silver.bid_companies

`bids` has one row per bid; a joint bid is one row, and its members are in `bid_companies`. Do not add prices over `bid_companies`.

| Column | Meaning |
| --- | --- |
| `opening_id`, `lot_no`, `bid_no` | The bid; `bid_no` is only a position |
| `bids.bidder` | As read |
| `bids.status` | `chosen` (provisional), `eliminated`, `not_chosen` |
| `bids.price_offered`, `price_checked`, `price_mad` | Price offered, price after the committee's check when printed, and the one to use |
| `bids.is_group`, `group_size` | As in `silver.lot_winners` |
| `bid_companies.member_no`, `company_id`, `name` | Each member -> `silver.companies` |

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
| `detail_html` | The detail page; holds the publication date and the small-firms yes/no field |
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
stored plan is **not necessarily the buyer's full plan**. A changed plan gets a new `plan_id` and the old one leaves the list; both stay here.
Each run lists last year (from 2026 on), this year and next year, as far as the portal offers them.

### tender_plans_seen

State: when each plan was on the list. `last_seen` stops when the buyer replaces or removes it.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `plan_id` | Primary key; same as `tender_plans_raw` |
| `first_seen`, `last_seen` | First and latest listing it appeared in |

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
| `engine` | How it was read: `docx`, `openpyxl` (Excel), `xlrd` (old Excel), `pdfplumber` (PDF with text), `tesseract` (scan; tables rebuilt from their ruled lines, Arabic cells read several times). In `plan-tables-v4`, pages of plans without a scanned Arabic page are copies of `v3` |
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
| `object`, `nature`, `place`, `procedure` | As printed. When the object of a scanned line could not be read, `object` holds its `nature`. `place` can be a building or a department. The commune is not stored: `tenders/plan_places.py` works it out from buyer, place, project and object when read |
| `estimate_text`, `estimate`, `estimate_label` | Cell as printed; amount in MAD; column title. Thousands (*Kdhs*) and millions (*MDH*), stated in the cell or the title, are converted. Null amount when the cell holds several amounts, is unreadable, is under 1,000, is a year or a phone number, or is a scanned amount without decimals in a plan where the others have them (its decimal point was probably lost). Tax is stated only if the text or the title says HT or TTC |
| `period_text`, `month_from`, `month_to`, `period_label` | Cell as printed; first and last month (`YYYY-MM`); column title. The title matters: it can be the month of publication, launch **or bid opening** |
| `reserved_text` | Whether it is reserved for small firms, as printed: its own column, or a mark such as "Réservé", "PME" or "Non réservé aux PME" typed in another cell (a "30%" mark is not kept: it can be the buyer's yearly quota). On scans it can hold other text; silver reads it as yes, no or unknown |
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

### seed/sectors.csv

The nine types of works. Will become the `:Sector` nodes of the graph.

| Column | Meaning |
| --- | --- |
| `sector` | Stable ID |
| `name`, `name_fr` | Name in English and French |

### seed/projects.csv

Known major projects, entered by hand, with the words that find their tenders. `uv run python -m seed.projects` checks the file and
counts what each project matches; `--titles` lists them, `--check` compares with the titles labelled by hand, and `--review` lists the
tenders near a project that nobody has decided. Loaded into
`silver.projects` and as `:Project` nodes.

| Column | Meaning |
| --- | --- |
| `project_id` | Stable ID |
| `name` | Name in French |
| `part_of` | The project that contains this one (a station of the high-speed line); empty = none |
| `sector` | -> `seed/sectors.csv` |
| `code` | HCP code of the commune, or of the province; empty = several places, or not known |
| `owner` | Who builds or buys it; empty = not checked |
| `status` | `announced`, `in_progress` (contracts awarded or open recently, or the source says so), `completed`, `paused`; empty = not checked |
| `budget_mad` | Announced total from the press, not a contract amount: never add it to `silver.lots` |
| `match`, `exclude` | Regular expressions on `project_key(title)`: no accents, capitals, punctuation or small words (de, du, la, a...), roads as `rr320`, `oulad` and `zemamra` spelled one way. Empty `match` = no tender expected on the portal |
| `near` | Loose words that never link: they put a tender without a project on the review list. Sets separated by `\|`; every word of a set must begin a word of the title, in any order. `exclude` applies here too |
| `confidence` | `high`, or `medium` when the grouping, place or figures are partly inferred |
| `source` | `portal <tender or notice id>`, or a link |
| `checked_on`, `note` | When it was checked, and what to know |

### seed/award_corrections.csv

Values read by eye on the scan. They replace what was extracted, in silver only.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation`, `lot_no` | The lot, as numbered in `silver.lots` |
| `amount_mad` | Amount on the scan; empty = not corrected. An amount equal to the extracted one confirms it |
| `winner` | Winner on the scan; empty = not corrected. Write a joint bid as `GROUPEMENT A et STE B` |
| `note` | When it was read, and what was wrong |

### seed/company_aliases.csv

Decisions on company names that look alike (`silver.build --review` lists them).

| Column | Meaning |
| --- | --- |
| `name`, `same_as` | The two names; `same_as` is the one to keep |
| `decision` | `same` merges them; `different` stops the pair from being suggested again |
| `note` | Why |

### seed/plan_corrections.csv

Corrections to plan lines, applied in silver only.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `plan_id`, `item_from`, `item_to` | The lines, as numbered in `tender_plan_items` |
| `field`, `value` | `year`, `estimate`, `category`, `object`, `project` (the heading the line is under), `small_firms` (`yes` or `no`): the value on the page. `joins`: the line is the end of item `value`. `repeats`: it is the same contract as `planned_id` `value`. `heading` (`yes`): it is a heading, not a contract |
| `note` | When it was read, and what was wrong |

### seed/plan_link_decisions.csv

Links between a notice and a planned contract decided by reading both texts.

| Column | Meaning |
| --- | --- |
| `org_acronyme`, `ref_consultation` | The award (its source publication, `is_source`) or open notice |
| `plan_id`, `item` | The planned contract; when a newer plan repeats it, the decision holds for the newer line |
| `decision` | `same` links them; `different` rules the line out |
| `note` | Why |

### seed/project_link_decisions.csv

Whether a tender belongs to a project, decided by reading. Every award and open notice of 20M MAD or more gets a project or `none`; those without either are
listed by `silver.build --review` and `seed.projects --review`. A wrong project, tender or decision stops the build. A line here takes the tender
off the review list (loose words and misspellings; `seed.projects --review`, or the monitor's `/review` page) for that project. The buttons of
`/review` write lines here; links change at the next `silver.build`.

| Column | Meaning |
| --- | --- |
| `kind`, `item_key` | As in `silver.project_links` |
| `project_id` | -> `seed/projects.csv`; empty with `none` |
| `decision` | `same` links them, and replaces what the rules say for this tender; `different` rules the project out; `none`: it belongs to no project of the list, so no rule links it (if a project added later is named in its title, the review list says so) |
| `note` | Why; `decided on the review page` when nothing was typed there |

### seed/project_link_suggestions.csv

What Claude suggests for tenders on the review list, from the title only. Shown on the monitor's `/review` page and used nowhere else: it never
links anything. Only `seed/project_link_decisions.csv` decides.

| Column | Meaning |
| --- | --- |
| `kind`, `item_key`, `project_id` | As in `seed/project_link_decisions.csv` |
| `suggestion` | `same`, `different` or `unsure` |
| `note` | Why |

### docs/journal/2026-12-29-project-llm-judge-answers.csv

The LLM's answers on the three unseen batches, behind the figures of the journal entry. Not read by any code.

| Column | Meaning |
| --- | --- |
| `readings`, `item_key` | The readings file and its line, which hold the title and the label |
| `project_id`, `answer`, `quote` | As in `tender_project_judgements` |

### docs/journal/2026-12-28-project-links-readings.csv

927 titles labelled by hand with their projects, used by `seed.projects --check`.

| Column | Meaning |
| --- | --- |
| `kind`, `item_key`, `title` | The tender; for a planned contract, project column and object |
| `amount_m_mad` | Awarded or estimated, millions |
| `drawn_as` | `matched` by the first patterns, `near` (shares a word with a project), `big` (other results and open notices of 10M MAD or more), `random`; `known` (seen before, not drawn); `fresh` (read after the patterns were written) |
| `projects` | Project ids separated by spaces; empty = none of the listed ones |
| `certain` | `no` = the title does not settle it; left out of the measure |
| `note` | Why |

### docs/journal/2026-12-23-unseen-notices-readings.csv

60 results read by hand from the scans, used by `tenders.check`.

| Column | Meaning |
| --- | --- |
| `ref_consultation` | The result |
| `winner`, `amount_mad`, `place` | What the scan says; empty when nothing was awarded |

## Graph (FalkorDB)

Holds entities and relations, no article text. News and communes are added to; the tender part (`:Buyer`, `:Tender`, `:Lot`, `:Project` and their
relations) is removed and rewritten from silver by `silver.graph`, so never edit it. Compute totals in PostgreSQL.

| Node | Key | Properties |
| --- | --- | --- |
| `:Feed` | `url` | `name`, `language` |
| `:Source` | `domain` | GDELT's source website |
| `:Article` | `url` | `title`, `published_at`, `language`, `feed_url` (RSS); `analyzed_at` = when the LLM read it; `gkg_record_id`, `gdelt_tone`, `gdelt_positive`, `gdelt_negative`, `gdelt_polarity`, `word_count` (GDELT) |
| `:Company` | `normalized_name` | `name`, `status` (always `candidate`: not verified), `first_seen`, `last_seen`; `tender_key` = `silver.companies.company_id` when it won or bid on a tender |
| `:Person` | `normalized_name` | `name`, `role`; people in public business or government roles only |
| `:Commune` | `id` (HCP code) | `name`, `name_ar`, `kind`, `province_code`, `province`, `region_code`, `region`, `population`, `census_year` (HCP legal population; a city's includes its arrondissements), `verified` (always true), `source` |
| `:Province` | `id` (HCP code) | `name`, `population` (sum of its communes), `census_year`, `verified`, `source`; the 75 provinces and préfectures |
| `:Region` | `id` (HCP code) | `name`, `population` (sum of its communes), `census_year`, `verified`, `source`; the 12 regions, Casablanca-Settat is `6` |
| `:Buyer` | `id` (`silver.buyers.buyer_id`) | `name`, `org_acronyme`, `commune_code`; only buyers with a tender in the graph |
| `:Tender` | `id` | See below |
| `:Lot` | `id` (`tender_id#lot_no`) | As in `silver.lots`: `lot_no`, `label`, `outcome`, `amount_mad`, `amount_min_mad`, `includes_tax`, `amount_other_currency`, `amount_status`, `amount_rule`; `joint_bid`. When its bid opening was collected: `bids_received`, `estimate_mad`, `reference_price_mad`. Lots of an `opened` tender have the outcome of the opening (`chosen` = provisional winner) and no amount; an open notice has no lots here |
| `:Sector` | `id` | `name`, `name_fr`, `verified`; the types of works in `seed/sectors.csv` |
| `:Project` | `id` (`silver.projects.project_id`) | `name`, `status`, `owner`, `budget_mad` (press figure) with `budget_confidence`, `note`, `source`, `checked_on`, `verified` (always true) |

**`:Tender`** holds awards, open notices, planned contracts and bid openings. `id` is `silver.tenders.tender_id`, `silver.open_notices.notice_id`,
`silver.planned_contracts.planned_id` or `silver.openings.opening_id`. An opening joins its result, or else its call for bids, and is a node of its own only without either. A call for bids whose result is published is one node, under the result's `tender_id`.

| Property | Meaning |
| --- | --- |
| `stage` | `planned`; `open`, `closed` (deadline passed, no result yet) or `withdrawn`, as of the last listing, so also compare `deadline` with today; `opened` (bids opened, no result in our data); `result` |
| `outcome` | Results only, as in `silver.tenders` |
| `portal_refs` | Every portal notice of this tender, `org_acronyme:ref_consultation` |
| `place_name`, `place_level`, `place_how` | As in silver. `LOCATED_IN` carries the same place as a link |
| `province_code` | HCP code of the province, whether the place is a commune or a province |
| `deadline`, `first_deadline`, `estimate_mad`, `estimate_rule` | From the call for bids; for planned contracts `estimate_mad` with `estimate_status` |
| `opening_date` | Results and `opened`; the date of the bid opening when the result gives none |
| `first_published`, `is_construction` | Results only |
| `bid_lots_left_out` | Present when the bid opening was collected: its lots that failed a check, so without bids here |
| `small_firms` | Reserved for small firms: from the plan line or the call for bids; absent = not stated |
| `budget_year`, `month_from`, `month_to`, `month_kind`, `project`, `category`, `scanned` | Planned contracts only |
| `in_force` | Planned contracts only: false when a newer plan dropped the line (kept because a notice is linked to it) |
| `title`, `reference`, `procedure`, `published_at` | As in silver |

| Relation | Meaning | Properties |
| --- | --- | --- |
| `(:Buyer)-[:ISSUED]->(:Tender)` | Publishes or plans it | Shared ones |
| `(:Tender)-[:LOCATED_IN]->(:Commune)`, `(:Province)` or `(:Region)` | The most precise place known, one per tender; none when national or outside the region. The region means "somewhere in it": several places, or none named. For everything in a province or region, follow `PART_OF` upwards: `-[:LOCATED_IN]->()-[:PART_OF*0..4]->(:Region)` | `how` |
| `(:Lot)-[:PART_OF]->(:Tender)` | Lot of a result; one even when the tender is not split | Shared ones |
| `(:Company)-[:WON]->(:Lot)` | Won it, alone or in a joint bid | `winner_printed`, `joint_bid`, `group_size` |
| `(:Company)-[:BID_ON]->(:Lot)` | Bid on it, alone or jointly; only for the openings collected so far. One per member of a joint bid, with the same `bid_no` and price: never add them up | `status` (`chosen` is provisional, `not_chosen`, `eliminated`), `price_mad`, `price_offered_mad`, `includes_tax`, `bid_no`, `joint_bid`, `group_size`, `bidder_printed`; `won` = the company has the award of this lot, absent when there is no award |
| `(:Tender)-[:HAS_TYPE]->(:Sector)` | Type of works; may have several | `word` that gave the type |
| `(:Tender)-[:PLANNED_AS]->(:Tender)` | The planned contract it came from | `outcome` (`clear` or `likely`), `score`, `how` |
| `(:Tender)-[:BELONGS_TO]->(:Project)` | Part of this major project; may have several, the most precise ones only. For everything in a project: `-[:BELONGS_TO]->()-[:PART_OF*0..4]->(:Project)`, each tender once | `outcome` (`clear` or `likely`), `how`, `evidence` |

These eight share `source` (portal page, or `plan <plan_key>`), `extracted_by`, `event_date`, `published_at`, `first_seen`,
`last_confirmed` and `confidence`. Confidence is the share found right in hand checks (`CONFIDENCE` in `silver/graph.py`), 1.0 for the
buyer as published and for links and winners read by hand; it is missing where nothing was measured (`LOCATED_IN`, `PART_OF`). On `WON` it is about
the winner; for the amount read the lot's `amount_status` and `amount_rule`. `extracted_by` on `WON` is `seed/award_corrections.csv` when the
winner was read by hand, else the prompt version. On `BELONGS_TO` it is a cautious figure (0.99 clear, 0.88 likely): no error was
found, but the labels also served to write the patterns. On `BID_ON` it is 0.93 for the same reason: no error in
44 lots read by eye.

Projects also have `(:Project)-[:PART_OF]->(:Project)`, `(:Project)-[:LOCATED_IN]->(:Commune)` or `(:Province)` (none when in several places)
and `(:Project)-[:HAS_TYPE]->(:Sector)`, from `seed/projects.csv`, with `source`, `extracted_by` and `last_confirmed`.

News and communes:

| Relation | Meaning | Properties |
| --- | --- | --- |
| `(:Feed)-[:PUBLISHED]->(:Article)` | Came from this feed | - |
| `(:Source)-[:PUBLISHED]->(:Article)` | Came from this website, via GDELT | - |
| `(:Article)-[:MENTIONS]->(:Company)` | The article names the company | `extracted_by` (`llm` or `gdelt`), `extracted_at`, `confidence` (LLM only) |
| `(:Article)-[:MENTIONS_PERSON]->(:Person)` | The article names the person | `extracted_at` |
| `(:Commune)-[:PART_OF]->(:Commune)` | Arrondissement to préfecture d'arrondissements to city | - |
| `(:Commune)-[:PART_OF]->(:Province)-[:PART_OF]->(:Region)` | Only a commune that is not part of a city is linked to the province, so there is one path up | - |

A label or property appears in the graph only once its pipeline has written it.
