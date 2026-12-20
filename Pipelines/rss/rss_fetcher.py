"""
RSS feed fetcher.

Fetches and parses RSS/Atom feeds using feedparser, filters by recency,
and optionally scrapes full article text.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import feedparser
import requests
import yaml
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent.parent
CONFIG_FILE = ROOT / "config" / "rss_feeds.yaml"

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str) -> str:
    """Remove HTML tags and unescape HTML entities."""
    import html
    return html.unescape(_HTML_TAG_RE.sub("", text or "")).strip()


def _parse_date(entry: dict) -> datetime:
    """Extract a timezone-aware datetime from a feedparser entry."""
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc)
            except Exception:
                continue
    return datetime.now(timezone.utc)


@dataclass
class Article:
    url: str
    feed_name: str
    feed_url: str
    title: str
    published_at: datetime
    full_text: str
    language: str


# ---------------------------------------------------------------------------
# Full-article scrapers
# ---------------------------------------------------------------------------
# Each scraper receives (url: str, timeout: int) and returns the article text.
# Register new scrapers here; the key matches the `scraper:` field in rss_feeds.yaml.

def _scrape_lematin(url: str, timeout: int) -> str:
    """Fetch a LeMatin article and extract the body from .article-desc."""
    resp = requests.get(url, timeout=timeout, headers={"User-Agent": feedparser.USER_AGENT})
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    tag = soup.find(class_="article-desc")
    return tag.get_text(separator="\n", strip=True) if tag else ""


def _scrape_challenge(url: str, timeout: int) -> str:
    """Fetch a challend article and extract the body from .entry-content."""
    resp = requests.get(url, timeout=timeout, headers={"User-Agent": feedparser.USER_AGENT})
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    tag = soup.find(class_="entry-content")
    return tag.get_text(separator="\n", strip=True) if tag else ""


SCRAPERS: dict[str, Callable[[str, int], str]] = {
    "lematin": _scrape_lematin,
    "challenge" : _scrape_challenge
}


def scrape_full_text(url: str, scraper_name: str, timeout: int) -> str:
    """
    Dispatch to the named scraper.  Returns empty string on any failure so
    the caller can fall back to the RSS summary.
    """
    scraper = SCRAPERS.get(scraper_name)
    if scraper is None:
        raise KeyError(f"No scraper registered for '{scraper_name}'")
    return scraper(url, timeout)


# ---------------------------------------------------------------------------

def _entry_text(entry: dict) -> str:
    """Longest text the feed carries: full content (e.g. Hespress) beats the summary."""
    candidates = [entry.get("summary", "")] + [c.get("value", "") for c in entry.get("content", [])]
    return max((_strip_html(c) for c in candidates), key=len, default="")


def load_feeds_config(config_path: Path = CONFIG_FILE) -> dict:
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def fetch_feed(feed: dict, lookback_days: int, timeout: int) -> list[Article] | None:
    """Fetch a single RSS/Atom feed, returning articles within the lookback window.

    Returns None on fetch/parse error (caller should treat as failure),
    or a list (possibly empty) when the feed was parsed successfully.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)

    try:
        parsed = feedparser.parse(feed["url"], request_headers={"Connection": "close"})
    except Exception as e:
        print(f"  [WARN] Could not fetch feed '{feed['name']}': {e}")
        return None

    if parsed.get("bozo") and not parsed.get("entries"):
        print(f"  [WARN] Malformed feed '{feed['name']}': {parsed.get('bozo_exception', 'unknown error')}")
        return None

    articles = []
    for entry in parsed.get("entries", []):
        url = entry.get("link") or entry.get("id", "")
        title = _strip_html(entry.get("title", ""))
        if not url or not title:
            continue

        published_at = _parse_date(entry)
        if published_at < cutoff:
            continue

        scraper_name = feed.get("scraper")
        if scraper_name:
            try:
                full_text = scrape_full_text(url, scraper_name, timeout) or title
            except Exception as e:
                print(f"    [WARN] Scraper '{scraper_name}' failed for {url}: {e}")
                full_text = _entry_text(entry) or title
        else:
            full_text = _entry_text(entry) or title

        articles.append(Article(
            url=url,
            feed_name=feed["name"],
            feed_url=feed["url"],
            title=title,
            published_at=published_at,
            full_text=full_text,
            language=feed.get("language", "fr"),
        ))

    return articles


def fetch_all_feeds(config: dict) -> tuple[list[Article], list[str]]:
    """
    Fetch all enabled feeds from config, deduplicating articles by URL.
    Returns (articles sorted newest-first, list of failed feed names).
    A failed feed is one where fetch_feed returned None (network/parse error).
    """
    fetcher_cfg = config.get("fetcher", {})
    lookback_days = fetcher_cfg.get("lookback_days", 7)
    timeout = fetcher_cfg.get("request_timeout", 15)
    feedparser.USER_AGENT = fetcher_cfg.get("user_agent", "Morocco-KG-Bot/1.0")

    seen_urls: set[str] = set()
    all_articles: list[Article] = []
    failed_feeds: list[str] = []

    for feed in config.get("feeds", []):
        if not feed.get("enabled", True):
            continue
        print(f"  Fetching: {feed['name']} ...")
        result = fetch_feed(feed, lookback_days, timeout)
        if result is None:
            failed_feeds.append(feed["name"])
            print(f"    [FAIL] Feed '{feed['name']}' could not be fetched.")
            continue
        for article in result:
            if article.url not in seen_urls:
                seen_urls.add(article.url)
                all_articles.append(article)
        print(f"    {len(result)} articles (before dedup)")

    all_articles.sort(key=lambda a: a.published_at, reverse=True)
    print(f"  Total unique articles: {len(all_articles)}")
    return all_articles, failed_feeds
