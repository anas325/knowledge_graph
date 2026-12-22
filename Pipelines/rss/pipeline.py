"""
Moroccan media RSS pipeline entry point.

  Phase 1 — Fetch feeds, store raw articles in PostgreSQL (append-only) and
            article metadata in FalkorDB (idempotent).
  Phase 2 — LLM entity extraction on RSS articles not analyzed yet (resumable).

Usage:
    cd Pipelines
    uv run python -m rss.pipeline
    uv run python -m rss.pipeline --no-extract   # fetch and store only, no LLM
"""

import argparse
import os
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()

CONFIG_FILE = Path(__file__).parent.parent / "config" / "rss_feeds.yaml"

from db import pg
from db.db import get_graph
from rss.analyzer import build_analyzer
from rss.graph_loader import ensure_constraints, get_unanalyzed_articles, store_articles, store_extraction
from rss.raw_store import load_full_texts, store_raw_articles
from rss.rss_fetcher import fetch_all_feeds


def load_config() -> dict:
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def main(extract: bool = True) -> None:
    config = load_config()
    llm_cfg = config.get("llm", {})
    inter_article_delay: float = llm_cfg.get("inter_article_delay", 0)

    print("=== Moroccan Media RSS Pipeline ===\n")

    graph = get_graph()
    graph.query("RETURN 1")  # fail fast if unreachable
    ensure_constraints(graph)

    with pg.connect() as conn:
        pg.ensure_schema(conn)

        # --- Phase 1: fetch and store ---
        print("Phase 1 — Fetching RSS feeds...")
        articles, failed_feeds = fetch_all_feeds(config)
        print()
        for name in failed_feeds:
            print(f"  [WARN] feed failed: {name}")

        enabled_count = sum(1 for f in config.get("feeds", []) if f.get("enabled", True))
        if enabled_count and len(failed_feeds) == enabled_count:
            raise RuntimeError(f"All {enabled_count} enabled RSS feeds failed — aborting pipeline.")

        inserted = store_raw_articles(conn, articles)
        store_articles(graph, articles)
        print(f"  {inserted} new raw articles stored, {len(articles)} articles upserted in the graph.\n")

        # --- Phase 2: extraction ---
        if not extract:
            print("Extraction skipped (--no-extract). Done.")
            return
        print("Phase 2 — Running LLM extraction...")
        to_analyze = get_unanalyzed_articles(graph)
        texts = load_full_texts(conn, [a.url for a in to_analyze])
        print(f"  {len(to_analyze)} articles pending extraction.\n")
        if not to_analyze:
            print("Nothing to analyze. Done.")
            return

        analyzer = build_analyzer(llm_cfg)
        failed = 0
        for article in tqdm(to_analyze):
            article.full_text = texts.get(article.url) or article.title
            try:
                store_extraction(graph, article.url, analyzer.analyze(article))
            except Exception as e:
                failed += 1
                print(f"  [WARN] Extraction failed for '{article.title[:60]}': {e}")
            if inter_article_delay > 0:
                time.sleep(inter_article_delay)

        if failed == len(to_analyze):
            raise RuntimeError(f"LLM extraction failed for all {failed} articles — aborting.")
        print(f"\nDone. {len(to_analyze) - failed} analyzed, {failed} failed (retried next run).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-extract", action="store_true", help="fetch and store only; skip the LLM step")
    args = ap.parse_args()
    required = ["FALKORDB_PASSWORD", "DATABASE_URL"] + ([] if args.no_extract else ["OPENROUTER_API_KEY"])
    missing = [v for v in required if not os.getenv(v)]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}")
    main(extract=not args.no_extract)
