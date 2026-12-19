"""
FalkorDB storage for GDELT GKG records. Writes are batched with UNWIND and idempotent (MERGE).

Schema (shares :Article and :Person with the RSS pipeline):
  (:Source {domain})
  (:Article {url, published_at, gkg_record_id, gdelt_tone, gdelt_positive,
             gdelt_negative, gdelt_polarity, word_count})
  (:Theme {code})
  (:Location {id, name, country_code, adm1, lat, lon})
  (:Person {normalized_name, name})
  (:Organization {normalized_name, name})
  (:GdeltFile {name})        # processed-file marker, makes runs resumable

  (Source)-[:PUBLISHED]->(Article)
  (Article)-[:HAS_THEME]->(Theme)
  (Article)-[:MENTIONS_LOCATION]->(Location)
  (Article)-[:MENTIONS_PERSON]->(Person)
  (Article)-[:MENTIONS_ORGANIZATION]->(Organization)

GDELT articles are linked from :Source, not :Feed, so the RSS LLM analyzer never picks them up.
If the same URL also arrives via RSS, both pipelines enrich the same :Article node.
"""

from datetime import datetime, timezone

from falkordb import Graph

from db.db import ensure_unique_constraints

from .parser import GkgRecord, normalize_name

# (label, property) pairs that must be unique.
_UNIQUE = [
    ("Article", "url"),
    ("Person", "normalized_name"),
    ("Source", "domain"),
    ("Theme", "code"),
    ("Location", "id"),
    ("Organization", "normalized_name"),
    ("GdeltFile", "name"),
]


def ensure_constraints(graph: Graph) -> None:
    ensure_unique_constraints(graph, _UNIQUE)


def get_processed_files(graph: Graph) -> set[str]:
    result = graph.query("MATCH (g:GdeltFile) RETURN g.name AS name")
    return {row[0] for row in result.result_set}


def mark_file_processed(graph: Graph, name: str, kept: int, total: int) -> None:
    graph.query(
        "MERGE (g:GdeltFile {name: $name}) SET g.kept = $kept, g.total = $total, g.processed_at = $processed_at",
        params={"name": name, "kept": kept, "total": total,
                "processed_at": datetime.now(timezone.utc).isoformat()},
    )


def store_records(graph: Graph, records: list[GkgRecord]) -> None:
    if not records:
        return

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
        params={"rows": rows},
    )

    themes = [{"url": r.url, "code": t} for r in records for t in r.themes]
    if themes:
        graph.query(
            """
            UNWIND $rows AS row
            MATCH (a:Article {url: row.url})
            MERGE (t:Theme {code: row.code})
            MERGE (a)-[:HAS_THEME]->(t)
            """,
            params={"rows": themes},
        )

    locations = [
        {"url": r.url, "id": l.id, "name": l.name, "cc": l.country_code,
         "adm1": l.adm1, "lat": l.lat, "lon": l.lon}
        for r in records for l in r.locations
    ]
    if locations:
        graph.query(
            """
            UNWIND $rows AS row
            MATCH (a:Article {url: row.url})
            MERGE (l:Location {id: row.id})
            SET l.name = row.name, l.country_code = row.cc, l.adm1 = row.adm1,
                l.lat = row.lat, l.lon = row.lon
            MERGE (a)-[:MENTIONS_LOCATION]->(l)
            """,
            params={"rows": locations},
        )

    persons = [
        {"url": r.url, "norm": normalize_name(p), "name": p}
        for r in records for p in r.persons if normalize_name(p)
    ]
    if persons:
        graph.query(
            """
            UNWIND $rows AS row
            MATCH (a:Article {url: row.url})
            MERGE (p:Person {normalized_name: row.norm})
            ON CREATE SET p.name = row.name
            MERGE (a)-[:MENTIONS_PERSON]->(p)
            """,
            params={"rows": persons},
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
            MERGE (o:Organization {normalized_name: row.norm})
            ON CREATE SET o.name = row.name
            MERGE (a)-[:MENTIONS_ORGANIZATION]->(o)
            """,
            params={"rows": orgs},
        )
