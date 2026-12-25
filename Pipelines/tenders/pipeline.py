"""
Tender portal scraper (marchespublics.gov.ma): award results for construction works
in Casablanca-Settat, stored raw in PostgreSQL. Nothing goes to the graph yet: the PRD
gates the full tender pipeline on a 200-result sample (milestone 4).

For each search result it stores the result card, the detail page and every attached
notice file (usually a PDF, often a scan). Resumable: stored announcements are skipped.

Usage:
    cd Pipelines
    uv run python -m tenders.pipeline --limit 200   # collect up to 200 new results, newest first
    uv run python -m tenders.pipeline --limit 0     # everything the portal still displays
    uv run python -m tenders.pipeline --report      # sample statistics, no requests
"""

import argparse
import io
import os
import zipfile
from collections import Counter
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()

CONFIG_FILE = Path(__file__).parent.parent / "config" / "tenders.yaml"

from db import pg
from tenders.parser import parse_detail, parse_list_page
from tenders.portal import Portal, PortalBlocked
from tenders.store import known_documents, known_notices, store_document, store_notice


def collect(limit: int) -> None:
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    search = cfg["search"]
    portal = Portal(cfg)

    with pg.connect() as conn:
        pg.ensure_schema(conn)
        done = known_notices(conn)
        have_docs = known_documents(conn)

        # 1. Walk the result pages first (PRADO paging is stateful), then fetch details.
        cards = []
        seen = set()
        on_display = None
        try:
            for page in portal.search(search["announce_type"], search["category"],
                                      list(search["places"])):
                if page.total is not None and not cards and not seen:
                    on_display = page.total
                    print(f"=== Tender portal === {page.total} results on display")
                new_on_page = 0
                for card in parse_list_page(page.html):
                    key = (card.org_acronyme, card.ref_consultation)
                    if key in seen:
                        continue
                    seen.add(key)
                    new_on_page += 1
                    if key not in done:
                        cards.append(card)
                if new_on_page == 0:
                    break  # pager stuck or past the end
                if limit and len(cards) >= limit:
                    break
        except PortalBlocked as e:
            raise SystemExit(f"[STOP] {e}")
        cards = cards[:limit] if limit else cards
        print(f"{len(seen)} results listed, {len(cards)} new to fetch")

        # 2. Detail page and notice files for each new result.
        run_id = conn.execute("INSERT INTO tender_collect_runs (on_display, to_fetch) VALUES (%s, %s) RETURNING id",
                              (on_display, len(cards))).fetchone()[0]
        n_docs = n_failed = 0
        try:
            for card in tqdm(cards):
                org, ref = card.org_acronyme, card.ref_consultation
                try:
                    n_docs += _fetch_one(portal, conn, card, have_docs, search["announce_type"])
                except requests.RequestException as e:
                    n_failed += 1  # not marked done: the next run retries it
                    conn.execute("UPDATE tender_collect_runs SET failed = %s WHERE id = %s", (n_failed, run_id))
                    tqdm.write(f"  [WARN] {org}/{ref}: {e}")
            conn.execute("UPDATE tender_collect_runs SET finished_at = now() WHERE id = %s", (run_id,))
        except PortalBlocked as e:
            print(f"[STOP] {e}")
        print(f"Done. Stored {n_docs} files; {n_failed} results failed and will be retried.")


def _fetch_one(portal, conn, card, have_docs: set, announce_type: int) -> int:
    """Detail page and notice files for one result; returns the number of files stored."""
    org, ref = card.org_acronyme, card.ref_consultation
    n_docs = 0
    detail_html = portal.detail(org, ref)
    detail = parse_detail(detail_html)
    for doc in detail.documents:
        if (org, doc.id_avis) in have_docs:
            continue
        content, file_name = portal.document(org, ref, doc.id_avis)
        store_document(conn, org, ref, doc.id_avis, file_name, content)
        have_docs.add((org, doc.id_avis))
        n_docs += 1
    # The notice row goes last: it marks the result as done.
    store_notice(conn, org, ref, announce_type, card.html, detail_html)
    return n_docs


def _classify(name: str, content: bytes, prefix: str = "") -> str:
    from pypdf import PdfReader

    if name.lower().endswith(".docx") or content[:2] == b"PK" and b"word/document.xml" in content:
        return f"{prefix}word .docx (text)"
    if not content.startswith(b"%PDF"):
        return f"{prefix}other (.{name.rsplit('.', 1)[-1].lower() if '.' in name else '?'})"
    try:
        reader = PdfReader(io.BytesIO(content))
        chars = sum(len((p.extract_text() or "").strip()) for p in reader.pages)
    except Exception:
        return f"{prefix}pdf unreadable"
    return f"{prefix}pdf with text" if chars > 200 else f"{prefix}pdf scanned (needs OCR)"


def report() -> None:
    """What the stored sample contains, to judge the PRD milestone-4 gate."""
    with pg.connect() as conn:
        notices = conn.execute(
            "SELECT org_acronyme, ref_consultation, list_html, detail_html FROM tender_notices_raw"
        ).fetchall()
        docs = conn.execute(
            "SELECT org_acronyme, ref_consultation, file_name, content FROM tender_documents_raw"
        ).fetchall()

    procs, buyers, places = Counter(), Counter(), Counter()
    dates = []
    for _, _, list_html, detail_html in notices:
        cards = parse_list_page(f"<div>{list_html}</div>")
        if cards:
            c = cards[0]
            procs[c.procedure] += 1
            buyers[c.buyer] += 1
            places[c.places] += 1
        published = parse_detail(detail_html).published_at
        if published:
            dates.append(published)

    kinds = Counter()
    with_doc = set()
    for org, ref, name, content in docs:
        with_doc.add((org, ref))
        if zipfile.is_zipfile(io.BytesIO(content)) and b"word/document.xml" not in content:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                for member in z.namelist():
                    if not member.endswith("/"):
                        kinds[_classify(member, z.read(member), "in zip: ")] += 1
        else:
            kinds[_classify(name or "", content)] += 1

    print(f"Announcements stored: {len(notices)}; with at least one file: {len(with_doc)}")
    if dates:
        print(f"Published (date de mise en ligne): {min(dates):%Y-%m-%d} to {max(dates):%Y-%m-%d}, "
              f"{len(dates)} dated")
    print(f"Files: {len(docs)}")
    for k, v in kinds.most_common():
        print(f"  {k}: {v}")
    print("Procedures:", dict(procs.most_common()))
    print("Places:", dict(places.most_common(10)))
    print("Top buyers:")
    for b, n in buyers.most_common(10):
        print(f"  {n:4d}  {b}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200, help="max new results to fetch (0 = all)")
    ap.add_argument("--report", action="store_true", help="print stats of what is stored")
    args = ap.parse_args()
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    if args.report:
        report()
    else:
        collect(args.limit)
