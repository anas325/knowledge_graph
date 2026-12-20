"""
GDELT GKG storage: raw rows and file state in PostgreSQL, graph facts in FalkorDB.

Graph (shares :Article and :Company with the RSS pipeline):
  (:Source {domain})
  (:Article {url, published_at, gkg_record_id, gdelt_tone, gdelt_positive,
             gdelt_negative, gdelt_polarity, word_count})
  (:Company {normalized_name, name, status: "candidate", first_seen, last_seen})

  (Source)-[:PUBLISHED]->(Article)
  (Article)-[:MENTIONS {extracted_by: "gdelt", extracted_at}]->(Company)

GDELT organizations become candidate Company nodes. Themes, locations and people are
not put in the graph; they remain in the raw row (gdelt_gkg_raw). People are left out
because GDELT gives no role to check against the public-role rule.
GDELT articles hang off :Source, not :Feed, so the RSS LLM extraction never picks them up.
"""

from datetime import datetime, timezone

import psycopg
from falkordb import Graph

from db.db import ensure_unique_constraints

from .parser import GkgRecord, normalize_name

# (label, property) pairs that must be unique.
_UNIQUE = [
    ("Article", "url"),
    ("Company", "normalized_name"),
    ("Source", "domain"),
]


def ensure_constraints(graph: Graph) -> None:
    ensure_unique_constraints(graph, _UNIQUE)


# --- PostgreSQL ------------------------------------------------------------

def get_processed_files(conn: psycopg.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM gdelt_files").fetchall()}


def store_raw_records(conn: psycopg.Connection, file_name: str, records: list[GkgRecord]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO gdelt_gkg_raw (record_id, url, file_name, raw_row)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (record_id) DO NOTHING
            """,
            [(r.record_id, r.url, file_name, r.raw) for r in records],
        )


def mark_file_processed(conn: psycopg.Connection, name: str, kept: int, total: int) -> None:
    conn.execute(
        """
        INSERT INTO gdelt_files (name, kept, total) VALUES (%s, %s, %s)
        ON CONFLICT (name) DO UPDATE SET kept = EXCLUDED.kept, total = EXCLUDED.total,
                                         processed_at = now()
        """,
        (name, kept, total),
    )


# --- Graph -----------------------------------------------------------------

def store_records(graph: Graph, records: list[GkgRecord]) -> None:
    if not records:
        return
    now = datetime.now(timezone.utc).isoformat()

    rows = [
        {
            "url": r.url,
            "source": r.source,
            "published_at": r.published_at.isoformat(),
            "record_id": r.record_id,
            "tone": r.tone,
            "positive": r.positive,
            "negative": r.negative,
            "polarity": r.polarity,
            "word_count": r.word_count,
        }
        for r in records
    ]
    graph.query(
        """
        UNWIND $rows AS row
        MERGE (a:Article {url: row.url})
        ON CREATE SET a.published_at = row.published_at
        SET a.gkg_record_id = row.record_id,
            a.gdelt_tone = row.tone,
            a.gdelt_positive = row.positive,
            a.gdelt_negative = row.negative,
            a.gdelt_polarity = row.polarity,
            a.word_count = row.word_count
        MERGE (s:Source {domain: row.source})
        MERGE (s)-[:PUBLISHED]->(a)
        """,
        {"rows": rows},
    )

    orgs = [
        {"url": r.url, "norm": normalize_name(o), "name": o}
        for r in records for o in r.organizations if normalize_name(o)
    ]
    if orgs:
        graph.query(
            """
            UNWIND $rows AS row
            MATCH (a:Article {url: row.url})
            MERGE (c:Company {normalized_name: row.norm})
            ON CREATE SET c.name = row.name, c.status = "candidate", c.first_seen = $now
            SET c.last_seen = $now
            MERGE (a)-[m:MENTIONS]->(c)
            ON CREATE SET m.extracted_by = "gdelt", m.extracted_at = $now
            """,
            {"rows": orgs, "now": now},
        )
