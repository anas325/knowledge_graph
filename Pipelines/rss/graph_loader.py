"""
FalkorDB storage for RSS articles and extracted entities.

Article text lives in PostgreSQL (raw_articles); the graph keeps metadata only.

Schema:
  (:Feed {url, name, language})
  (:Article {url, title, published_at, language, feed_url, analyzed_at})
  (:Company {normalized_name, name, status: "candidate", first_seen, last_seen})
  (:Person {normalized_name, name, role})        # public business/government roles only

  (Feed)-[:PUBLISHED]->(Article)
  (Article)-[:MENTIONS {confidence, extracted_by, extracted_at}]->(Company)
  (Article)-[:MENTIONS_PERSON {extracted_at}]->(Person)
"""

from datetime import datetime, timezone

from falkordb import Graph

from db.db import ensure_unique_constraints

from .models import ArticleExtraction
from .rss_fetcher import Article

# (label, property) pairs that must be unique.
_UNIQUE = [
    ("Article", "url"),
    ("Feed", "url"),
    ("Company", "normalized_name"),
    ("Person", "normalized_name"),
]


def ensure_constraints(graph: Graph) -> None:
    ensure_unique_constraints(graph, _UNIQUE)


def store_articles(graph: Graph, articles: list[Article]) -> None:
    """MERGE Feed and Article nodes plus PUBLISHED. Idempotent; no article text."""
    if not articles:
        return
    rows = [
        {
            "url": a.url,
            "title": a.title,
            "published_at": a.published_at.isoformat(),
            "language": a.language,
            "feed_url": a.feed_url,
            "feed_name": a.feed_name,
        }
        for a in articles
    ]
    graph.query(
        """
        UNWIND $rows AS row
        MERGE (f:Feed {url: row.feed_url})
        SET f.name = row.feed_name, f.language = row.language
        MERGE (a:Article {url: row.url})
        SET a.title = row.title,
            a.published_at = row.published_at,
            a.language = row.language,
            a.feed_url = row.feed_url
        MERGE (f)-[:PUBLISHED]->(a)
        """,
        {"rows": rows},
    )


def get_unanalyzed_articles(graph: Graph) -> list[Article]:
    """RSS articles (published by a Feed) with no extraction yet. full_text is left empty;
    the caller fills it from PostgreSQL."""
    result = graph.query(
        """
        MATCH (f:Feed)-[:PUBLISHED]->(a:Article)
        WHERE a.analyzed_at IS NULL
        RETURN a.url, a.title, a.published_at, a.language, f.url, f.name
        """
    )
    articles = []
    for url, title, published_iso, language, feed_url, feed_name in result.result_set:
        published_at = datetime.fromisoformat(published_iso)
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        articles.append(Article(
            url=url,
            feed_name=feed_name,
            feed_url=feed_url,
            title=title or "",
            published_at=published_at,
            full_text="",
            language=language or "fr",
        ))
    return articles


def store_extraction(graph: Graph, article_url: str, extraction: ArticleExtraction) -> None:
    now = datetime.now(timezone.utc).isoformat()

    companies = [
        {"norm": c.normalized_name, "name": c.name, "confidence": c.confidence}
        for c in extraction.companies
        if c.normalized_name
    ]
    if companies:
        graph.query(
            """
            MATCH (a:Article {url: $url})
            UNWIND $rows AS row
            MERGE (c:Company {normalized_name: row.norm})
            ON CREATE SET c.name = row.name, c.status = "candidate", c.first_seen = $now
            SET c.last_seen = $now
            MERGE (a)-[m:MENTIONS]->(c)
            SET m.confidence = row.confidence, m.extracted_by = "llm", m.extracted_at = $now
            """,
            {"url": article_url, "rows": companies, "now": now},
        )

    people = [
        {"norm": p.normalized_name, "name": p.name, "role": p.role.strip()}
        for p in extraction.public_people()
    ]
    if people:
        graph.query(
            """
            MATCH (a:Article {url: $url})
            UNWIND $rows AS row
            MERGE (p:Person {normalized_name: row.norm})
            ON CREATE SET p.name = row.name
            SET p.role = row.role
            MERGE (a)-[m:MENTIONS_PERSON]->(p)
            SET m.extracted_at = $now
            """,
            {"url": article_url, "rows": people, "now": now},
        )

    # Mark analyzed last, so a failure above leaves the article queued for retry.
    graph.query(
        "MATCH (a:Article {url: $url}) SET a.analyzed_at = $now",
        {"url": article_url, "now": now},
    )
