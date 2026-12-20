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

CREATE OR REPLACE FUNCTION forbid_raw_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME;
END
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER raw_articles_append_only
    BEFORE UPDATE ON raw_articles FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
CREATE OR REPLACE TRIGGER gdelt_gkg_raw_append_only
    BEFORE UPDATE ON gdelt_gkg_raw FOR EACH ROW EXECUTE FUNCTION forbid_raw_update();
