# Data overview

How the data is stored, on one page. Details of every column: [data-dictionary.md](data-dictionary.md).
Update this page when a table is added, renamed or removed.

## The three layers

**Bronze** (as collected) → **Silver** (clean and linked) → **Graph** (for the AI agent)

| Layer | Where | Rule |
| --- | --- | --- |
| Bronze | PostgreSQL, schema `public` | Never changed, only added to |
| Silver | PostgreSQL, schema `silver` | Rebuilt on every run; never edit a row |
| Graph | FalkorDB | Tender part copied from silver |

For tenders, **read silver**. Go back to bronze only to check where a value came from.

## Silver: the tables to query

**Awards**

| Table | One row per | Joins to |
| --- | --- | --- |
| `tenders` | tender with a result | `buyers` by `buyer_id` |
| `lots` | lot, with its amount | `tenders` by `tender_id` |
| `lot_winners` | winner of a lot | `lots` by `tender_id`, `lot_no` |

**Bids**

| Table | One row per | Joins to |
| --- | --- | --- |
| `openings` | bid opening | `tenders` by `tender_id` |
| `opening_lots` | lot opened | `openings` by `opening_id` |
| `bids` | bid, with its price | `opening_lots` by `opening_id`, `lot_no` |
| `bid_companies` | company in a bid | `bids` by `opening_id`, `lot_no`, `bid_no` |

**What is coming**

| Table | One row per | Joins to |
| --- | --- | --- |
| `open_notices` | call for bids | `tenders` by `tender_id`, once it has a result |
| `open_lots` | lot of a call for bids | `open_notices` by `notice_id` |
| `plans` | buyer's plan file | `buyers` by `buyer_id` |
| `planned_contracts` | planned contract | `plans` by `plan_key` |

**Shared by all**

| Table | One row per | Joins to |
| --- | --- | --- |
| `buyers` | buyer | - |
| `companies` | company that won or bid | `lot_winners`, `bid_companies` by `company_id` |
| `projects` | major project | `project_links` by `project_id` |

**Links and labels**

| Table | Says |
| --- | --- |
| `plan_checks`, `plan_links` | Was this tender in the buyer's plan, and on which line |
| `project_links` | Which major project a tender belongs to |
| `work_types` | Type of works: roads, buildings, water... |
| `tender_notices` | Which portal pages make up a tender |
| `company_names` | Every spelling of a company |

## Bronze: where it comes from

| Source | Collected | Read from it |
| --- | --- | --- |
| Award results | `tender_notices_raw`, `tender_documents_raw` | `tender_document_text`, `tender_extractions` |
| Bid openings | `tender_openings_raw`, `tender_opening_files_raw` | `tender_opening_text`, `tender_opening_extractions` |
| Calls for bids | `tender_open_raw` | - |
| Buyers' plans | `tender_plans_raw`, `tender_plan_files_raw` | `tender_plan_tables`, `tender_plan_items` |
| News | `raw_articles`, `gdelt_gkg_raw` | Graph only, no silver yet |
| Census | `census_population` | - |

Corrections and decisions made by hand are CSV files in `Pipelines/seed/`.

## Graph: the main paths

- Buyer → `ISSUED` → Tender → `LOCATED_IN` → Commune, Province or Region
- Company → `WON` or `BID_ON` → Lot → `PART_OF` → Tender
- Tender → `BELONGS_TO` → Project
- Article → `MENTIONS` → Company

## Five traps

1. **Award totals:** add `lots.amount_mad` where `outcome = 'awarded'`. Never add over winners: a joint bid repeats the amount.
2. **Trust:** `amount_status` says how sure an amount is. `single_reading` was read only once.
3. **Plans:** keep only `issue IS NULL AND valid_to IS NULL`, or you count old versions.
4. **Bids are a sample**, and a bid marked `chosen` is provisional. The award is in `lots`.
5. **Open calls:** `status = 'open'` is as of the last listing. Compare `deadline` with today.
