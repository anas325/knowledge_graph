"""
Extracts of bid-opening minutes (extraits de PV) for works in Casablanca-Settat, stored raw in PostgreSQL. An extract usually
lists every bidder, their prices, who was eliminated and who the committee chose. That choice is provisional: the final award is
the result notice (tenders/pipeline.py), which is why the extracts have tables of their own.

Pace: one request at a time, delay_seconds under openings: in config/tenders.yaml. On 2026-12-30 the portal dropped every connection
after about 160 requests, four at a time; the same day a run with 3 s between requests kept stalling, and one with 10 s was
dropped after 33 extracts, then after 1 or 2: ask for small batches (--limit). When the portal refuses or drops
us, the run waits and goes on, twice as long each time (WAITS); RECOVERED extracts stored since the last wait bring it back to the first one.
Refused again after the longest wait, it stops.

Resumable: each extract is stored as it arrives, page of the list by page. Stored ones are skipped, failed ones are tried again by the
next run.

Usage:
    cd Pipelines
    uv run python -m tenders.openings               # every extract on display and not stored, newest first
    uv run python -m tenders.openings --new         # stop listing at the first page with nothing new (once all are stored)
    uv run python -m tenders.openings --limit 100   # at most 100
    uv run python -m tenders.openings --report      # what is stored, no requests
"""

import argparse
import hashlib
import time
from collections import Counter

import requests
import yaml
from dotenv import load_dotenv

load_dotenv()

from db import pg
from tenders.parser import ListCard, detail_title, parse_detail, parse_list_page
from tenders.pipeline import CONFIG_FILE, _classify
from tenders.portal import Portal, PortalBlocked

WAITS = (2, 4, 8, 16, 32)   # minutes, after each refusal or drop in a row; then the run stops
RECOVERED = 10              # extracts stored since the last wait before the waits start again from the shortest
REFUSED = (PortalBlocked, requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)


def _refused(e: Exception) -> bool:
    return isinstance(e, REFUSED) or getattr(getattr(e, "response", None), "status_code", None) == 429


def _fetch(portal: Portal, conn, card: ListCard) -> int:
    """Store one extract with its files; returns the number of files."""
    org, ref = card.org_acronyme, card.ref_consultation
    detail = portal.detail(org, ref)
    files = [(d.id_avis, *portal.document(org, ref, d.id_avis)) for d in parse_detail(detail).documents]
    with conn.transaction():
        for id_avis, content, name in files:
            conn.execute("""INSERT INTO tender_opening_files_raw (org_acronyme, ref_consultation, id_avis, file_name, content, sha256)
                            VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                         (org, ref, id_avis, name, content, hashlib.sha256(content).hexdigest()))
        conn.execute("""INSERT INTO tender_openings_raw (org_acronyme, ref_consultation, list_html, detail_html)
                        VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""", (org, ref, card.html, detail))
    return len(files)


def _walk(portal: Portal, conn, cfg: dict, done: set, counts: Counter, only_new: bool, limit: int) -> None:
    """Go through the list, newest first, storing each page's missing extracts before asking for the next page."""
    search, seen, started = cfg["search"], set(), time.monotonic()
    for n, page in enumerate(portal.search(cfg["openings"]["announce_type"], search["category"], list(search["places"])), 1):
        cards = {(c.org_acronyme, c.ref_consultation): c for c in parse_list_page(page.html)}
        if not cards.keys() - seen:
            break                                   # past the end
        seen |= cards.keys()
        fresh = [key for key in cards if key not in done]
        if only_new and not fresh:
            break
        for key in fresh:
            try:
                counts["files"] += _fetch(portal, conn, cards[key])
            except (PortalBlocked, requests.RequestException) as e:
                if _refused(e):
                    raise
                counts["failed"] += 1
                print(f"  [WARN] {'/'.join(key)}: {str(e)[:150]}", flush=True)
            else:
                counts["stored"] += 1
                counts["since_pause"] += 1
            done.add(key)                           # a failed one waits for the next run
            if limit and counts["stored"] >= limit:
                return
        print(f"  page {n}, {len(seen)} of {page.total} listed: {counts['stored']} extracts stored by this run, {counts['failed']} failed, "
              f"{(time.monotonic() - started) / 60:.0f} min", flush=True)


def collect(limit: int, only_new: bool) -> None:
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    counts, pauses = Counter(), 0
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        done = {tuple(r) for r in conn.execute("SELECT org_acronyme, ref_consultation FROM tender_openings_raw")}
        print(f"=== Bid openings === {len(done)} already stored", flush=True)
        while True:
            try:
                _walk(Portal(cfg | cfg["openings"]), conn, cfg, done, counts, only_new, limit)
                break
            except (PortalBlocked, requests.RequestException) as e:
                if counts["since_pause"] >= RECOVERED:
                    pauses = 0
                counts["since_pause"] = 0
                if not _refused(e) or pauses == len(WAITS):
                    raise SystemExit(f"[STOP] after {pauses} pauses, {counts['stored']} extracts stored by this run: {str(e)[:200]}")
                wait, pauses = WAITS[pauses], pauses + 1
                print(f"  [PAUSE] {time.strftime('%H:%M')}, {wait} minutes, {counts['stored']} stored so far: {str(e)[:150]}", flush=True)
            time.sleep(wait * 60)          # then from the top of the list: the search does not survive a drop
    print(f"Done. {counts['stored']} extracts and {counts['files']} files stored; {counts['failed']} failed and will be retried by the next run.")


def report() -> None:
    with pg.connect() as conn:
        pages = conn.execute("SELECT detail_html FROM tender_openings_raw").fetchall()
        size, with_file = conn.execute("""SELECT coalesce(sum(length(content)), 0), count(DISTINCT (org_acronyme, ref_consultation))
                                          FROM tender_opening_files_raw""").fetchone()
        kinds = Counter()
        with conn.transaction(), conn.cursor(name="files") as rows:     # read in parts: the files are large together
            rows.itersize = 100
            for name, content in rows.execute("SELECT file_name, content FROM tender_opening_files_raw"):
                kinds[_classify(name or "", bytes(content))] += 1
    years = Counter(d.year if (d := detail_title(html)[1]) else None for html, in pages)
    print(f"{len(pages)} extracts stored, {with_file} with a file, {size / 1e6:,.0f} MB")
    print("  put online:", ", ".join(f"{y}: {n}" for y, n in sorted(years.items(), key=lambda x: x[0] or 0)))
    for kind, n in kinds.most_common():
        print(f"  {n:5}  {kind}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0, help="max extracts to fetch (0 = all)")
    ap.add_argument("--new", action="store_true", help="stop listing at the first page with nothing new")
    ap.add_argument("--report", action="store_true", help="what is stored, no requests")
    args = ap.parse_args()
    report() if args.report else collect(args.limit, args.new)
