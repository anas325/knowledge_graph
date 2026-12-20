"""Raw RSS articles in PostgreSQL (append-only)."""

import psycopg

from .rss_fetcher import Article


def store_raw_articles(conn: psycopg.Connection, articles: list[Article]) -> int:
    """Insert articles not stored yet; existing rows are never touched. Returns rows inserted."""
    inserted = 0
    with conn.cursor() as cur:
        for a in articles:
            cur.execute(
                """
                INSERT INTO raw_articles (url, feed_name, feed_url, title, published_at, language, full_text)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (url) DO NOTHING
                """,
                (a.url, a.feed_name, a.feed_url, a.title, a.published_at, a.language, a.full_text),
            )
            inserted += cur.rowcount
    return inserted


def load_full_texts(conn: psycopg.Connection, urls: list[str]) -> dict[str, str]:
    if not urls:
        return {}
    rows = conn.execute(
        "SELECT url, full_text FROM raw_articles WHERE url = ANY(%s)", (urls,)
    ).fetchall()
    return dict(rows)
