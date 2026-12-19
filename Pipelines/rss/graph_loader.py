"""
FalkorDB storage for RSS articles and sentiment scores.

Schema:
  (:Feed {url, name, language})
  (:Article {url, title, published_at, full_text, language, feed_url})
  (:Company {ticker, name})
  (:Sector {name})
  (:SentimentScore {article_url, sentiment, score, confidence, reasoning, analyzed_at})

  (Feed)-[:PUBLISHED]->(Article)
  (Article)-[:MENTIONS]->(Company)
  (Article)-[:MENTIONS]->(Sector)
  (Article)-[:HAS_SENTIMENT]->(SentimentScore)
  (Company)-[:BELONGS_TO]->(Sector)
"""

import re
from datetime import datetime, timezone

from falkordb import Graph

from db.db import ensure_unique_constraints

from .models import ArticleSentiment
from .rss_fetcher import Article

# (label, property) pairs that must be unique.
_UNIQUE = [
    ("Article", "url"),
    ("Feed", "url"),
    ("Company", "ticker"),
    ("Sector", "name"),
    ("SentimentScore", "article_url"),
    ("Event", "fingerprint"),
    ("Person", "normalized_name"),
]


def ensure_constraints(graph: Graph) -> None:
    ensure_unique_constraints(graph, _UNIQUE)


def seed_companies(graph: Graph, companies: list[dict]) -> None:
    """MERGE all companies from companies.csv as :Company nodes."""
    for c in companies:
        ticker = c.get("ticker", "").strip()
        name = c.get("company_name", "").strip()
        if not ticker:
            continue
        graph.query(
            "MERGE (c:Company {ticker: $ticker}) SET c.name = $name",
            params={"ticker": ticker, "name": name},
        )


def seed_sectors(graph: Graph, companies: list[dict]) -> None:
    """MERGE unique :Sector nodes derived from the secteur column."""
    seen: set[str] = set()
    for c in companies:
        raw = c.get("secteur", "").strip()
        sector = re.sub(r"^MASI\s+", "", raw).strip()
        if not sector or sector in seen:
            continue
        seen.add(sector)
        graph.query(
            "MERGE (s:Sector {name: $name})",
            params={"name": sector},
        )


def seed_company_sectors(graph: Graph, companies: list[dict]) -> None:
    """MERGE (Company)-[:BELONGS_TO]->(Sector) from companies.csv."""
    for c in companies:
        ticker = c.get("ticker", "").strip()
        raw = c.get("secteur", "").strip()
        sector = re.sub(r"^MASI\s+", "", raw).strip()
        if not ticker or not sector:
            continue
        graph.query(
            """
            MATCH (c:Company {ticker: $ticker})
            MATCH (s:Sector {name: $sector})
            MERGE (c)-[:BELONGS_TO]->(s)
            """,
            params={"ticker": ticker, "sector": sector},
        )


# ---------------------------------------------------------------------------
# Phase 1 — raw article storage
# ---------------------------------------------------------------------------

def get_stored_article_urls(graph: Graph) -> set[str]:
    """Return URLs of Article nodes already published by an RSS Feed (GDELT-only articles don't count)."""
    result = graph.query(
        "MATCH (:Feed)-[:PUBLISHED]->(a:Article) RETURN a.url AS url",
    )
    return {row[0] for row in result.result_set}


def store_articles_raw(graph: Graph, articles: list[Article]) -> None:
    """Store Feed, Article, and PUBLISHED relationship — no sentiment."""
    for article in articles:
        published_at = article.published_at.isoformat()

        graph.query(
            "MERGE (f:Feed {url: $url}) SET f.name = $name, f.language = $language",
            params={"url": article.feed_url, "name": article.feed_name, "language": article.language},
        )

        graph.query(
            """
            MERGE (a:Article {url: $url})
            SET a.title = $title,
                a.published_at = $published_at,
                a.full_text = $full_text,
                a.language = $language,
                a.feed_url = $feed_url
            """,
            params={
                "url": article.url,
                "title": article.title,
                "published_at": published_at,
                "full_text": article.full_text[:2000],
                "language": article.language,
                "feed_url": article.feed_url,
            },
        )

        graph.query(
            """
            MATCH (f:Feed {url: $feed_url})
            MATCH (a:Article {url: $article_url})
            MERGE (f)-[:PUBLISHED]->(a)
            """,
            params={"feed_url": article.feed_url, "article_url": article.url},
        )


# ---------------------------------------------------------------------------
# Phase 2 — LLM analysis + sentiment storage
# ---------------------------------------------------------------------------

def get_unanalyzed_articles(graph: Graph) -> list[Article]:
    """Return Article nodes that have no SentimentScore yet."""
    result = graph.query(
        """
        MATCH (f:Feed)-[:PUBLISHED]->(a:Article)
        WHERE NOT (a)-[:HAS_SENTIMENT]->()
        RETURN a.url AS url, a.title AS title, a.published_at AS published_at,
               a.full_text AS full_text, a.language AS language,
               a.feed_url AS feed_url, f.name AS feed_name
        """,
    )
    articles = []
    for url, title, published_iso, full_text, language, feed_url, feed_name in result.result_set:
        published_at = datetime.fromisoformat(published_iso)
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        articles.append(Article(
            url=url,
            feed_name=feed_name,
            feed_url=feed_url,
            title=title,
            published_at=published_at,
            full_text=full_text or "",
            language=language or "fr",
        ))
    return articles


def _store_event_node(
    graph: Graph,
    article_url: str,
    sentiment: ArticleSentiment,
    analyzed_at: str,
) -> None:
    """MERGE an :Event node and link the article to it via :COVERS."""
    if not sentiment.event_fingerprint:
        return

    graph.query(
        """
        MERGE (e:Event {fingerprint: $fingerprint})
        ON CREATE SET
          e.event_type  = $event_type,
          e.event_date  = $event_date,
          e.first_seen  = $analyzed_at,
          e.article_count = 1
        ON MATCH SET
          e.article_count = e.article_count + 1
        WITH e
        MATCH (a:Article {url: $article_url})
        MERGE (a)-[:COVERS]->(e)
        """,
        params={
            "fingerprint":  sentiment.event_fingerprint,
            "event_type":   sentiment.event_type,
            "event_date":   sentiment.event_date,
            "analyzed_at":  analyzed_at,
            "article_url":  article_url,
        },
    )

    for ticker in sentiment.mentioned_tickers:
        graph.query(
            """
            MATCH (e:Event {fingerprint: $fingerprint})
            MATCH (c:Company {ticker: $ticker})
            MERGE (e)-[:INVOLVES]->(c)
            """,
            params={"fingerprint": sentiment.event_fingerprint, "ticker": ticker},
        )


def _store_person_nodes(
    graph: Graph,
    article_url: str,
    sentiment: ArticleSentiment,
) -> None:
    """MERGE :Person nodes and link them to the article and mentioned companies."""
    for person in sentiment.mentioned_people:
        norm = person.normalized_name
        if not norm:
            continue

        graph.query(
            """
            MERGE (p:Person {normalized_name: $norm})
            ON CREATE SET p.name = $name, p.role = $role
            ON MATCH SET p.name = $name
            WITH p
            MATCH (a:Article {url: $article_url})
            MERGE (a)-[:MENTIONS_PERSON]->(p)
            """,
            params={
                "norm":         norm,
                "name":         person.name,
                "role":         person.role,
                "article_url":  article_url,
            },
        )

        for ticker in sentiment.mentioned_tickers:
            graph.query(
                """
                MATCH (p:Person {normalized_name: $norm})
                MATCH (c:Company {ticker: $ticker})
                MERGE (p)-[:ASSOCIATED_WITH]->(c)
                """,
                params={"norm": norm, "ticker": ticker},
            )


def store_sentiment(
    graph: Graph,
    article_url: str,
    sentiment: ArticleSentiment,
) -> None:
    """Store SentimentScore and MENTIONS relationships for an already-stored article."""
    analyzed_at = datetime.now(timezone.utc).isoformat()

    graph.query(
        """
        MERGE (s:SentimentScore {article_url: $article_url})
        SET s.sentiment         = $sentiment,
            s.score             = $score,
            s.confidence        = $confidence,
            s.reasoning         = $reasoning,
            s.analyzed_at       = $analyzed_at,
            s.event_type        = $event_type,
            s.event_fingerprint = $event_fingerprint
        """,
        params={
            "article_url":       article_url,
            "sentiment":         sentiment.sentiment,
            "score":             sentiment.score,
            "confidence":        sentiment.confidence,
            "reasoning":         sentiment.reasoning,
            "analyzed_at":       analyzed_at,
            "event_type":        sentiment.event_type,
            "event_fingerprint": sentiment.event_fingerprint,
        },
    )

    graph.query(
        """
        MATCH (a:Article {url: $article_url})
        MATCH (s:SentimentScore {article_url: $article_url})
        MERGE (a)-[:HAS_SENTIMENT]->(s)
        """,
        params={"article_url": article_url},
    )

    for ticker in sentiment.mentioned_tickers:
        graph.query(
            """
            MATCH (a:Article {url: $article_url})
            MATCH (c:Company {ticker: $ticker})
            MERGE (a)-[:MENTIONS]->(c)
            """,
            params={"article_url": article_url, "ticker": ticker},
        )

    for sector in sentiment.mentioned_sectors:
        graph.query(
            """
            MATCH (a:Article {url: $article_url})
            MATCH (s:Sector {name: $name})
            MERGE (a)-[:MENTIONS]->(s)
            """,
            params={"article_url": article_url, "name": sector},
        )

    _store_event_node(graph, article_url, sentiment, analyzed_at)
    _store_person_nodes(graph, article_url, sentiment)


def store_sentiment_batch(
    graph: Graph,
    results: list[tuple[str, ArticleSentiment]],
) -> None:
    for article_url, sentiment in results:
        store_sentiment(graph, article_url, sentiment)
