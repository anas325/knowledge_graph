-- Raw store. Applied idempotently on every pipeline start (db/pg.py ensure_schema).
-- Raw tables are append-only: rows are inserted once and never updated (PRD rule).

CREATE TABLE IF NOT EXISTS raw_articles (
    url          text PRIMARY KEY,          -- same key as the graph's :Article {url}
    feed_name    text        NOT NULL,
    feed_url     text        NOT NULL,
    title        text        NOT NULL,
    published_at timestamptz NOT NULL,
    language     text,
    full_text    text        NOT NULL,
    fetched_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS gdelt_gkg_raw (
    record_id  text PRIMARY KEY,            -- GKGRECORDID
    url        text        NOT NULL,        -- links to :Article {url}
    file_name  text        NOT NULL,
    raw_row    text[]      NOT NULL,        -- all GKG columns exactly as published
    fetched_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS gdelt_gkg_raw_url_idx ON gdelt_gkg_raw (url);

-- Pipeline state: which 15-minute GKG files are done (not raw data, may be updated).
CREATE TABLE IF NOT EXISTS gdelt_files (
    name         text PRIMARY KEY,
    kept         integer     NOT NULL,
    total        integer     NOT NULL,
    processed_at timestamptz NOT NULL DEFAULT now()
);

-- Tender portal (marchespublics.gov.ma). One row per announcement, keyed like the portal.
CREATE TABLE IF NOT EXISTS tender_notices_raw (
    org_acronyme     text NOT NULL,         -- portal organisation code, e.g. g3h
    ref_consultation text NOT NULL,         -- portal announcement id, e.g. 1065938
    announce_type    integer NOT NULL,      -- search filter used (4 = résultat définitif)
    list_html        text NOT NULL,         -- the search-result card, as served
    detail_html      text NOT NULL,         -- the detail page, as served
    fetched_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, ref_consultation)
);

-- Files attached to an announcement (result notices are usually PDFs, often scanned).
CREATE TABLE IF NOT EXISTS tender_documents_raw (
    org_acronyme     text NOT NULL,
    ref_consultation text NOT NULL,
    id_avis          text NOT NULL,
    file_name        text,
    content          bytea NOT NULL,
    sha256           text NOT NULL,
    fetched_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, id_avis)
);
CREATE INDEX IF NOT EXISTS tender_documents_raw_notice_idx
    ON tender_documents_raw (org_acronyme, ref_consultation);

-- Pipeline state: one row per run of the award collector, so the monitor can show progress (not raw data, may be updated).
CREATE TABLE IF NOT EXISTS tender_collect_runs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at  timestamptz NOT NULL DEFAULT now(),
    on_display  integer,                    -- results the portal says it displays; NULL if it gave no total
    to_fetch    integer     NOT NULL,       -- results not stored yet when the run began fetching
    failed      integer     NOT NULL DEFAULT 0,  -- left for the next run
    finished_at timestamptz                 -- NULL while running, or if the run was cut short
);

-- State, not raw: one row per step of each daily run (tenders/daily.py).
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_at      timestamptz NOT NULL,       -- start of the whole run
    step        text        NOT NULL,
    started_at  timestamptz NOT NULL,
    finished_at timestamptz NOT NULL,
    attempts    integer     NOT NULL,
    status      text        NOT NULL,       -- ok | failed | skipped
    problem     text,                       -- why it failed
    output      text        NOT NULL,       -- end of what the command printed
    PRIMARY KEY (run_at, step)
);

-- Open consultations (bids still possible). A notice can change while open (deadline, estimate),
-- so each distinct version of its result card is one row; the newest is the current one.
CREATE TABLE IF NOT EXISTS tender_open_raw (
    org_acronyme     text NOT NULL,
    ref_consultation text NOT NULL,
    fingerprint      text NOT NULL,         -- hash of the card's text
    list_html        text NOT NULL,
    detail_html      text NOT NULL,
    lots_html        text,                  -- the lots popup, for notices split into lots
    fetched_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, ref_consultation, fingerprint)
);

-- State, not raw: when each open consultation was listed. Written only after a complete walk of
-- the list, so last_seen before the latest walk with a later deadline = withdrawn early.
CREATE TABLE IF NOT EXISTS tender_open_seen (
    org_acronyme     text NOT NULL,
    ref_consultation text NOT NULL,
    first_seen       timestamptz NOT NULL,
    last_seen        timestamptz NOT NULL,
    PRIMARY KEY (org_acronyme, ref_consultation)
);

-- Extracts of bid-opening minutes (extraits de PV; tenders/openings.py): bidders, their prices, the committee's choice. Kept apart
-- from the result notices because that choice is provisional.
CREATE TABLE IF NOT EXISTS tender_openings_raw (
    org_acronyme     text NOT NULL,
    ref_consultation text NOT NULL,         -- portal id of the extract; not the id of the tender or of its result notice
    list_html        text NOT NULL,
    detail_html      text NOT NULL,
    fetched_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, ref_consultation)
);
CREATE TABLE IF NOT EXISTS tender_opening_files_raw (
    org_acronyme     text  NOT NULL,
    ref_consultation text  NOT NULL,
    id_avis          text  NOT NULL,        -- portal file id
    file_name        text,
    content          bytea NOT NULL,
    sha256           text  NOT NULL,
    fetched_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, id_avis)
);

-- Text of those files, as tender_document_text, and what an LLM reads in it (tenders/openings_extract.py): bidders, prices and
-- provisional winner per lot, with the problems the checks found. Bidders' addresses and people's names are not kept.
CREATE TABLE IF NOT EXISTS tender_opening_text (
    org_acronyme text    NOT NULL,
    id_avis      text    NOT NULL,          -- tender_opening_files_raw row
    member       text    NOT NULL DEFAULT '',
    page         integer NOT NULL,
    engine       text    NOT NULL,
    text         text    NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, id_avis, member, page, engine)
);
CREATE TABLE IF NOT EXISTS tender_opening_extractions (
    org_acronyme     text  NOT NULL,
    ref_consultation text  NOT NULL,
    model            text  NOT NULL,
    prompt_version   text  NOT NULL,
    result           jsonb NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, ref_consultation, model, prompt_version)
);

-- Buyers' multi-year purchase plans (programmes prévisionnels): the list entry of every buyer in
-- the country, and the file itself for the buyers selected in tenders/upcoming.py.
CREATE TABLE IF NOT EXISTS tender_plans_raw (
    org_acronyme text    NOT NULL,
    plan_id      text    NOT NULL,          -- portal file id
    year         integer NOT NULL,          -- year the plan is listed under
    buyer        text    NOT NULL,          -- as listed, e.g. "RCO / CUS - Commune urbaine de SETTAT"
    list_html    text    NOT NULL,
    fetched_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, plan_id)
);
CREATE TABLE IF NOT EXISTS tender_plan_files_raw (
    org_acronyme text  NOT NULL,
    plan_id      text  NOT NULL,
    file_name    text,
    content      bytea NOT NULL,
    sha256       text  NOT NULL,
    fetched_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, plan_id)
);

-- State, not raw: when each plan was on the portal's list. A buyer that changes its plan uploads a new file with a new
-- plan_id and the old one leaves the list; both files stay in tender_plan_files_raw.
CREATE TABLE IF NOT EXISTS tender_plans_seen (
    org_acronyme text NOT NULL,
    plan_id      text NOT NULL,
    first_seen   timestamptz NOT NULL,
    last_seen    timestamptz NOT NULL,
    PRIMARY KEY (org_acronyme, plan_id)
);

-- Plan files read into text and tables, one row per page or sheet (tenders/plan_tables.py). Derived,
-- append-only: blocks = [{"text": ...} | {"table": [[cell, ...], ...]}] in reading order.
CREATE TABLE IF NOT EXISTS tender_plan_tables (
    org_acronyme text    NOT NULL,
    plan_id      text    NOT NULL,
    member       text    NOT NULL DEFAULT '', -- file inside a zip, '' for the file itself
    page         integer NOT NULL,            -- page or sheet, 1-based
    version      text    NOT NULL,            -- VERSION in plan_tables.py
    engine       text    NOT NULL,            -- docx | openpyxl | xlrd | pdfplumber | tesseract
    blocks       jsonb   NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, plan_id, member, page, version)
);

-- Planned contracts read from those tables by rule (tenders/plan_items.py), one row per contract line.
-- Derived, append-only per version. *_text columns are the cell as printed.
CREATE TABLE IF NOT EXISTS tender_plan_items (
    org_acronyme   text    NOT NULL,
    plan_id        text    NOT NULL,
    version        text    NOT NULL,        -- VERSION in plan_items.py
    item           integer NOT NULL,        -- order in the file, 1-based
    member         text    NOT NULL,        -- as in tender_plan_tables
    page           integer NOT NULL,
    budget_year    integer,                 -- heading above the table; NULL when unclear
    category       text,                    -- travaux | fournitures | services
    section        text,                    -- project the contract belongs to
    object         text    NOT NULL,
    nature         text,
    place          text,                    -- as printed, not matched to a commune
    procedure      text,
    estimate_text  text,
    estimate       numeric,                 -- MAD; NULL when absent or doubtful
    estimate_label text,                    -- column title (may say HT or TTC)
    period_text    text,
    month_from     text,                    -- YYYY-MM
    month_to       text,
    period_label   text,                    -- column title: publication, launch or bid opening
    reserved_text  text,                    -- reserved for small firms, as printed
    engine         text    NOT NULL,        -- 'tesseract' = read by OCR, may hold misread digits
    created_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, plan_id, version, item)
);

-- Text read from tender documents, one row per page. Derived, but kept append-only so a
-- result can always be traced to the engine and settings that produced it.
CREATE TABLE IF NOT EXISTS tender_document_text (
    org_acronyme text    NOT NULL,
    id_avis      text    NOT NULL,          -- tender_documents_raw row
    member       text    NOT NULL DEFAULT '', -- file inside a zip, '' for the document itself
    page         integer NOT NULL,          -- 1-based
    engine       text    NOT NULL,          -- e.g. "tesseract 5.4.0 fra+ara 300dpi" or "pdf-text"; "cells" = tables also read cell by cell
    text         text    NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, id_avis, member, page, engine)
);

-- Award facts extracted from notice text by an LLM, with per-value grounding flags.
CREATE TABLE IF NOT EXISTS tender_extractions (
    org_acronyme     text  NOT NULL,
    ref_consultation text  NOT NULL,
    model            text  NOT NULL,
    prompt_version   text  NOT NULL,
    result           jsonb NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_acronyme, ref_consultation, model, prompt_version)
);

-- What an LLM says about a title without a major project and the projects it looks like (tenders/project_judge.py).
-- "same" puts the tender on the review list; nothing here ever links one. Keyed by buyer and title, so the lines a
-- plan repeats, and the notice that follows with the same title, share one answer.
CREATE TABLE IF NOT EXISTS tender_project_judgements (
    buyer_id       text NOT NULL,           -- as in silver.buyers
    title          text NOT NULL,           -- as asked; planned contracts: "project column // object"
    project_id     text NOT NULL,           -- seed/projects.csv
    model          text NOT NULL,
    prompt_version text NOT NULL,
    answer         text NOT NULL CHECK (answer IN ('same', 'different', 'unsure')),
    quote          text NOT NULL,           -- words of the title the LLM gives as evidence; not checked; may be empty
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS tender_project_judgements_key
    ON tender_project_judgements (buyer_id, md5(title), project_id, model, prompt_version);

-- Census figures per HCP geographic code (seed data, from seed/communes.csv via seed.load).
-- Linked to the graph by code = (:Commune {id}).
CREATE TABLE IF NOT EXISTS census_population (
    code        text    NOT NULL,
    census_year integer NOT NULL,
    name        text    NOT NULL,
    population  integer NOT NULL,
    moroccans   integer,
    foreigners  integer,
    households  integer,
    source      text    NOT NULL,
    loaded_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (code, census_year)
);

-- The text to use for each page: a page whose tables were read cell by cell (engine '... cells')
-- wins, then an upright re-read ('... rotN') over sideways OCR; otherwise the newest row.
CREATE OR REPLACE VIEW tender_document_text_best AS
SELECT DISTINCT ON (org_acronyme, id_avis, member, page) *
FROM tender_document_text
ORDER BY org_acronyme, id_avis, member, page,
         (engine LIKE '% cells%') DESC, (engine LIKE '% rot%') DESC, created_at DESC;

CREATE OR REPLACE VIEW tender_opening_text_best AS
SELECT DISTINCT ON (org_acronyme, id_avis, member, page) *
FROM tender_opening_text
ORDER BY org_acronyme, id_avis, member, page,
         (engine LIKE '% cells%') DESC, (engine LIKE '% rot%') DESC, created_at DESC;

CREATE OR REPLACE FUNCTION forbid_raw_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME;
END
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER raw_articles_append_only
    BEFORE UPDATE ON raw_articles FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER gdelt_gkg_raw_append_only
    BEFORE UPDATE ON gdelt_gkg_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_notices_raw_append_only
    BEFORE UPDATE ON tender_notices_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_documents_raw_append_only
    BEFORE UPDATE ON tender_documents_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_open_raw_append_only
    BEFORE UPDATE ON tender_open_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_openings_raw_append_only
    BEFORE UPDATE ON tender_openings_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_opening_files_raw_append_only
    BEFORE UPDATE ON tender_opening_files_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_plans_raw_append_only
    BEFORE UPDATE ON tender_plans_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_plan_files_raw_append_only
    BEFORE UPDATE ON tender_plan_files_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_plan_tables_append_only
    BEFORE UPDATE ON tender_plan_tables FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_plan_items_append_only
    BEFORE UPDATE ON tender_plan_items FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_document_text_append_only
    BEFORE UPDATE ON tender_document_text FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_opening_text_append_only
    BEFORE UPDATE ON tender_opening_text FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_opening_extractions_append_only
    BEFORE UPDATE ON tender_opening_extractions FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_extractions_append_only
    BEFORE UPDATE ON tender_extractions FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER tender_project_judgements_append_only
    BEFORE UPDATE ON tender_project_judgements FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER census_population_append_only
    BEFORE UPDATE ON census_population FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();

-- ---------------------------------------------------------------------------------------------
-- SILVER: awards cleaned and linked (silver/awards.py). Everything above is the bronze layer.
-- Rebuilt whole from bronze + the CSVs in seed/ on every run, in one transaction, so nothing here
-- is a source: fix the rules or the CSVs, never these rows.
-- ---------------------------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS silver;

CREATE TABLE IF NOT EXISTS silver.buyers (
    buyer_id     text PRIMARY KEY,      -- org_acronyme:normalised name
    org_acronyme text NOT NULL,
    name         text NOT NULL,         -- as printed on the portal
    commune_code text                   -- HCP code when the buyer is a commune or arrondissement
);

CREATE TABLE IF NOT EXISTS silver.tenders (
    tender_id       text PRIMARY KEY,   -- org_acronyme:lowest ref_consultation of its publications
    buyer_id        text NOT NULL REFERENCES silver.buyers,
    reference       text,               -- the buyer's own reference
    title           text NOT NULL,
    procedure       text,
    outcome         text NOT NULL,      -- awarded | unsuccessful | cancelled | unclear | not_extracted
    is_construction boolean,            -- LLM judgement
    opening_date    date,
    first_published date,
    last_published  date,
    place_code      text,               -- HCP code (of the province when place_level = 'province')
    place_name      text,
    place_level     text NOT NULL,      -- commune | arrondissement | prefecture_arrondissements | province | or why there is none
    place_how       text,               -- evidence used by seed.match
    place_printed   text                -- the place as read in the notice
);

CREATE TABLE IF NOT EXISTS silver.tender_notices (
    org_acronyme     text NOT NULL,
    ref_consultation text NOT NULL,
    tender_id        text NOT NULL REFERENCES silver.tenders,
    published_at     date,
    is_source        boolean NOT NULL,  -- the publication whose lots, place and dates are used
    PRIMARY KEY (org_acronyme, ref_consultation)
);

CREATE TABLE IF NOT EXISTS silver.lots (
    tender_id             text    NOT NULL REFERENCES silver.tenders,
    lot_no                integer NOT NULL,   -- position in the notice, 1-based
    lot_label             text,
    outcome               text    NOT NULL,
    amount_mad            numeric,            -- NULL when rejected or missing; the maximum of a min/max contract
    amount_min_mad        numeric,
    includes_tax          boolean,
    amount_other_currency text,
    amount_status         text,               -- confirmed | single_reading | rejected | missing; NULL when not awarded
    amount_rule           text,               -- why (silver/amounts.py)
    amount_bronze         numeric,            -- as extracted, before any rule
    PRIMARY KEY (tender_id, lot_no)
);

CREATE TABLE IF NOT EXISTS silver.companies (
    company_id text PRIMARY KEY,        -- key of the name without legal form, spaces or marks
    name       text NOT NULL,           -- most frequent spelling
    status     text NOT NULL            -- candidate until matched to a verified company
);

CREATE TABLE IF NOT EXISTS silver.company_names (
    name       text PRIMARY KEY,        -- spelling seen
    company_id text NOT NULL REFERENCES silver.companies,
    how        text NOT NULL            -- same_key | approved_alias
);

CREATE TABLE IF NOT EXISTS silver.lot_winners (
    tender_id      text    NOT NULL,
    lot_no         integer NOT NULL,
    company_id     text    NOT NULL REFERENCES silver.companies,
    member_no      integer NOT NULL,
    is_group       boolean NOT NULL,    -- joint bid: every member shows the whole lot, so count amounts per lot
    group_size     integer NOT NULL,    -- 1 with is_group = members not separated
    name           text    NOT NULL,    -- this member as cleaned
    winner_printed text,                -- the whole winner cell as read
    PRIMARY KEY (tender_id, lot_no, member_no),
    FOREIGN KEY (tender_id, lot_no) REFERENCES silver.lots
);
ALTER TABLE silver.lot_winners
    ADD COLUMN IF NOT EXISTS winner_rule text;          -- extracted | read_on_scan (seed/award_corrections.csv)

-- Open notices and buyers' plans, cleaned (silver/upcoming.py), and the plan line each notice came from (silver/plan_match.py).
CREATE TABLE IF NOT EXISTS silver.open_notices (
    notice_id      text PRIMARY KEY,    -- org_acronyme:ref_consultation
    buyer_id       text NOT NULL REFERENCES silver.buyers,
    reference      text,
    title          text NOT NULL,
    procedure      text,
    status         text NOT NULL,       -- at the latest complete listing: open | closed (deadline passed) | withdrawn (gone before its deadline)
    published_at   date,
    deadline       timestamp,           -- Morocco time, newest version
    first_deadline timestamp,           -- as first seen; differs when the buyer moved it
    estimate_mad   numeric,             -- buyer's estimate, tax included
    estimate_rule  text,                -- notice | sum_of_lots; NULL = none given
    place_code     text,
    place_name     text,
    place_level    text NOT NULL,       -- as in silver.tenders
    place_how      text,
    place_printed  text,                -- place of execution, as the portal lists it
    tender_id      text REFERENCES silver.tenders,   -- its result, once published
    first_seen     timestamptz,
    last_seen      timestamptz
);

ALTER TABLE silver.open_notices
    ADD COLUMN IF NOT EXISTS small_firms boolean;   -- the consultation page's yes/no field; NULL = not stated

CREATE TABLE IF NOT EXISTS silver.open_lots (
    notice_id    text    NOT NULL REFERENCES silver.open_notices,
    lot_no       integer NOT NULL,
    title        text    NOT NULL,
    category     text,
    estimate_mad numeric,
    PRIMARY KEY (notice_id, lot_no)
);

CREATE TABLE IF NOT EXISTS silver.plans (
    plan_key       text PRIMARY KEY,    -- org_acronyme:plan_id
    buyer_id       text NOT NULL REFERENCES silver.buyers,
    year           integer NOT NULL,    -- year it is listed under
    published_at   date,
    file_name      text,
    status         text NOT NULL,       -- read | no_lines (nothing recognised) | not_read (file kind not supported)
    lines          integer NOT NULL,
    pages_unread   integer NOT NULL     -- pages with a table of five rows or more that gave no line: lines are missing
);
-- Versions (silver/plan_versions.py)
ALTER TABLE silver.plans
    ADD COLUMN IF NOT EXISTS first_seen   timestamptz,
    ADD COLUMN IF NOT EXISTS last_seen    timestamptz,
    ADD COLUMN IF NOT EXISTS listed       boolean,      -- on the portal at the latest listing of its year
    ADD COLUMN IF NOT EXISTS version_no   integer,      -- among the versions we hold; 1 = replaces none of them
    ADD COLUMN IF NOT EXISTS replaces     text,         -- plan_key of the version before
    ADD COLUMN IF NOT EXISTS replaces_how text;         -- whole (the full plan again) | changes (only what is new or different); NULL = not known

CREATE TABLE IF NOT EXISTS silver.planned_contracts (
    planned_id      text PRIMARY KEY,   -- org_acronyme:plan_id:item
    plan_key        text NOT NULL REFERENCES silver.plans,
    buyer_id        text NOT NULL REFERENCES silver.buyers,
    object          text NOT NULL,
    project         text,
    issue           text,               -- unreadable | no_subject | row_cut (end of the line before) | repeated (same contract on another line) | heading (a heading read as a line): leave out; NULL = usable
    category        text,               -- travaux | fournitures | services
    category_rule   text,               -- own_words | no_heading | by_hand; NULL = as the plan's headings say
    year            integer,            -- year planned for
    year_rule       text,               -- year_in_period | by_hand; NULL = heading of the table
    month_from      text,               -- YYYY-MM
    month_to        text,
    month_rule      text,               -- ocr_repaired | read_in_amount_column
    month_kind      text,               -- launch | bid_opening | execution; NULL = not stated
    procedure       text,               -- open | simplified | purchase_order | negotiated | architects | contest | agreement | several
    small_firms     boolean,            -- reserved for small firms and cooperatives; NULL = not stated
    estimate_mad    numeric,            -- NULL when rejected or missing
    estimate_status text NOT NULL,      -- confirmed (typed file, or read by hand) | single_reading (scan) | rejected | missing
    estimate_rule   text,
    estimate_text   text,               -- cell as printed
    place_code      text,
    place_name      text,
    place_level     text NOT NULL,      -- commune | arrondissement | ... | province | region | national | outside_region | multi_place
    place_how       text,
    place_printed   text,
    scanned         boolean NOT NULL    -- read by OCR
);
-- Versions: a line counts today when issue IS NULL AND valid_to IS NULL
ALTER TABLE silver.planned_contracts
    ADD COLUMN IF NOT EXISTS valid_from   date,         -- when the file was published
    ADD COLUMN IF NOT EXISTS valid_to     date,         -- when a newer file updated or dropped the line; NULL = in force
    ADD COLUMN IF NOT EXISTS end_reason   text,         -- updated | dropped
    ADD COLUMN IF NOT EXISTS previous_id  text,         -- the same contract in the version before
    ADD COLUMN IF NOT EXISTS next_id      text,         -- the same contract in the version after
    ADD COLUMN IF NOT EXISTS changes      text[];       -- object, category, year, period, procedure, estimate, place; empty = repeated as it was

-- One row per award (tender) and open notice: was it in the buyer's plan?
CREATE TABLE IF NOT EXISTS silver.plan_checks (
    kind        text NOT NULL,          -- award | open
    notice_key  text NOT NULL,          -- silver.tenders.tender_id | silver.open_notices.notice_id
    year        integer,                -- year of bid opening, else of publication
    outcome     text NOT NULL,          -- clear | likely | not_in_plan | plan_in_arabic | plan_names_no_works | no_plan_for_year | no_plan
    score       numeric,
    how         text,
    PRIMARY KEY (kind, notice_key)
);

CREATE TABLE IF NOT EXISTS silver.plan_links (
    kind        text NOT NULL,
    notice_key  text NOT NULL,
    planned_id  text NOT NULL REFERENCES silver.planned_contracts,
    PRIMARY KEY (kind, notice_key, planned_id),
    FOREIGN KEY (kind, notice_key) REFERENCES silver.plan_checks
);

-- Bid openings (silver/openings.py): only the lots that pass every check. The committee's choice is provisional; awards are in silver.lots.
CREATE TABLE IF NOT EXISTS silver.openings (
    opening_id     text PRIMARY KEY,    -- org_acronyme:ref_consultation of the extract, not of the tender
    buyer_id       text NOT NULL REFERENCES silver.buyers,
    reference      text,
    title          text NOT NULL,
    procedure      text,
    opening_date   date,                -- NULL when not found in the text
    published_at   date,                -- extract put online
    place_code     text,
    place_name     text,
    place_level    text NOT NULL,       -- as in silver.tenders
    place_how      text,
    place_printed  text,                -- place of execution, as the portal lists it
    tender_id      text REFERENCES silver.tenders,          -- its result, when we hold it
    notice_id      text REFERENCES silver.open_notices,     -- its call for bids, when we hold it
    lots_left_out  integer NOT NULL     -- lots read that failed a check: not in opening_lots
);

CREATE TABLE IF NOT EXISTS silver.opening_lots (
    opening_id          text    NOT NULL REFERENCES silver.openings,
    lot_no              integer NOT NULL,   -- position in the extract, 1-based; not the lot_no of silver.lots
    lot_label           text,               -- lot number as printed
    outcome             text    NOT NULL,   -- chosen (provisional) | unsuccessful | cancelled
    includes_tax        boolean,            -- prices; NULL = not stated
    estimate_mad        numeric,            -- buyer's estimate, only when printed
    reference_price_mad numeric,
    bids                integer NOT NULL,
    PRIMARY KEY (opening_id, lot_no)
);

CREATE TABLE IF NOT EXISTS silver.bids (
    opening_id     text    NOT NULL,
    lot_no         integer NOT NULL,
    bid_no         integer NOT NULL,
    bidder         text    NOT NULL,    -- as read; a joint bid is one row
    status         text    NOT NULL,    -- chosen (provisional) | eliminated | not_chosen
    price_offered  numeric,
    price_checked  numeric,             -- after the committee's check, when printed
    price_mad      numeric,             -- the one to use: checked, else offered
    is_group       boolean NOT NULL,
    group_size     integer NOT NULL,    -- 1 with is_group = members not separated
    PRIMARY KEY (opening_id, lot_no, bid_no),
    FOREIGN KEY (opening_id, lot_no) REFERENCES silver.opening_lots
);

CREATE TABLE IF NOT EXISTS silver.bid_companies (
    opening_id text    NOT NULL,
    lot_no     integer NOT NULL,
    bid_no     integer NOT NULL,
    member_no  integer NOT NULL,
    company_id text    NOT NULL REFERENCES silver.companies,
    name       text    NOT NULL,
    PRIMARY KEY (opening_id, lot_no, bid_no, member_no),
    FOREIGN KEY (opening_id, lot_no, bid_no) REFERENCES silver.bids
);

-- Type of works by the words of the title (silver/work_types.py); several per item, no row when no word is known.
CREATE TABLE IF NOT EXISTS silver.work_types (
    kind        text NOT NULL,          -- award | open | planned | opening
    item_key    text NOT NULL,          -- silver.tenders.tender_id | open_notices.notice_id | planned_contracts.planned_id | openings.opening_id
    sector      text NOT NULL,          -- seed/sectors.csv
    word        text NOT NULL,          -- the word of the title that gave the type
    PRIMARY KEY (kind, item_key, sector)
);

-- Known major projects (seed/projects.csv) and the tenders that belong to them (silver/project_match.py).
CREATE TABLE IF NOT EXISTS silver.projects (
    project_id  text PRIMARY KEY,
    name        text NOT NULL,
    part_of     text REFERENCES silver.projects,    -- the project that contains this one
    sector      text NOT NULL,          -- seed/sectors.csv
    place_code  text,                   -- HCP code of a commune or province; NULL = several places
    owner       text,
    status      text NOT NULL,          -- announced | in_progress | completed | paused | unknown
    budget_mad  numeric,                -- figure given by the source: never add it to awards or to the budget of the whole
    confidence  text,
    source      text NOT NULL,
    checked_on  text NOT NULL,
    note        text
);

-- Several projects per tender are possible. Only the most precise ones: the whole is reached through part_of.
CREATE TABLE IF NOT EXISTS silver.project_links (
    kind        text NOT NULL,          -- award | open | planned
    item_key    text NOT NULL,          -- silver.tenders.tender_id | open_notices.notice_id | planned_contracts.planned_id
    project_id  text NOT NULL REFERENCES silver.projects,
    outcome     text NOT NULL,          -- clear | likely
    how         text NOT NULL,          -- read by hand | title | plan link | plan project
    evidence    text NOT NULL,          -- words that name the project, or the key of the linked notice or planned contract
    PRIMARY KEY (kind, item_key, project_id)
);
