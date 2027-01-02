"""
What is coming next on the tender portal: consultations still open for bids, and buyers' multi-year
purchase plans (programmes prévisionnels). Raw storage in PostgreSQL only, no graph writes yet.

Open consultations: works in Casablanca-Settat, the search settings of config/tenders.yaml. The portal
gives the estimate, deadline and place as page text, so nothing here needs OCR or an LLM. The tender
file itself (DCE) is not fetched: the portal asks for the downloader's identity.

Plans: the portal lists only each buyer's latest file per year, so earlier versions are lost unless
collected in time. Every list entry is stored; files only for the buyers in_region() selects.

Usage:
    cd Pipelines
    uv run python -m tenders.upcoming              # open consultations: new ones and changed ones
    uv run python -m tenders.upcoming --plans      # list all plans, download the region's (--limit N)
    uv run python -m tenders.upcoming --report     # what is stored, no requests
"""

import argparse
import hashlib
import io
import os
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import requests
import yaml
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()

from common.names import normalize_name
from db import pg
from seed.match import Match, _lookup, _rows, match_commune, place_key
from tenders.parser import (ListCard, OpenLot, card_text, lots_popup, parse_list_page, parse_lots, parse_open_card,
                            parse_plan_list)
from tenders.pipeline import CONFIG_FILE, _classify
from tenders.plan_places import town_in_title
from tenders.portal import Portal, PortalBlocked


def _cfg() -> dict:
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _portal_now() -> datetime:
    """Portal local time, naive like the dates it prints."""
    return datetime.now(ZoneInfo("Africa/Casablanca")).replace(tzinfo=None)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- open consultations ------------------------------------------------------------

def collect_open(limit: int = 0) -> None:
    cfg = _cfg()
    search, portal = cfg["search"], Portal(cfg)
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        known = {tuple(r) for r in conn.execute(
            "SELECT org_acronyme, ref_consultation, fingerprint FROM tender_open_raw").fetchall()}
        cards: dict[tuple[str, str], ListCard] = {}
        total = None
        try:
            for page in portal.search_open(search["category"], list(search["places"]), _portal_now().date()):
                total = page.total
                found = {(c.org_acronyme, c.ref_consultation): c for c in parse_list_page(page.html)}
                if not found.keys() - cards.keys():
                    break
                cards.update(found)
        except PortalBlocked as e:
            raise SystemExit(f"[STOP] {e}")
        # The list can shift between pages while we walk it, so one or two may be missed or repeated.
        complete = total is not None and len(cards) >= total
        todo = [(key, c, fp) for key, c in cards.items()
                if (*key, fp := _sha(card_text(c.html).encode())) not in known]
        print(f"=== Open consultations === {total} on the portal, {len(cards)} listed, "
              f"{len(todo)} new or changed")
        if complete:
            conn.cursor().executemany(
                """INSERT INTO tender_open_seen VALUES (%s, %s, now(), now())
                   ON CONFLICT (org_acronyme, ref_consultation) DO UPDATE SET last_seen = excluded.last_seen""",
                list(cards))
        else:
            print("[WARN] incomplete list: last-seen dates not updated")

        n_failed = 0
        try:
            for (org, ref), card, fp in tqdm(todo[:limit] if limit else todo):
                try:
                    detail = portal.detail(org, ref)
                    popup = lots_popup(detail)
                    lots = portal.popup(popup) if popup else None
                except requests.RequestException as e:
                    n_failed += 1       # not stored: the next run retries it
                    tqdm.write(f"  [WARN] {org}/{ref}: {e}")
                    continue
                conn.execute(
                    """INSERT INTO tender_open_raw
                           (org_acronyme, ref_consultation, fingerprint, list_html, detail_html, lots_html)
                       VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (org, ref, fp, card.html, detail, lots))
        except PortalBlocked as e:
            print(f"[STOP] {e}")
        print(f"Done. {n_failed} failed and will be retried.")


@dataclass
class OpenNotice:
    card: ListCard
    deadline: datetime | None
    estimate_mad: float | None      # whole notice; the sum of its works lots when it is split
    lots: list[OpenLot]
    place: Match
    versions: int


def open_place(card: ListCard, title: str) -> Match:
    provinces = card.places.split(",")
    place = match_commune(None, provinces, title, card.buyer, title)
    return place if place.outcome == "commune" else town_in_title(title, provinces) or place


def open_notices(conn) -> list[OpenNotice]:
    """Consultations in the latest complete listing whose deadline has not passed, in their newest version."""
    rows = conn.execute(
        """SELECT DISTINCT ON (org_acronyme, ref_consultation) list_html, lots_html,
                  count(*) OVER (PARTITION BY org_acronyme, ref_consultation)
           FROM tender_open_raw JOIN tender_open_seen s USING (org_acronyme, ref_consultation)
           WHERE s.last_seen = (SELECT max(last_seen) FROM tender_open_seen)
           ORDER BY org_acronyme, ref_consultation, fetched_at DESC""").fetchall()
    out, now = [], _portal_now()
    for list_html, lots_html, versions in rows:
        card = parse_list_page(f"<div>{list_html}</div>")[0]
        facts = parse_open_card(list_html)
        if facts.deadline and facts.deadline < now:
            continue
        lots = parse_lots(lots_html) if lots_html else []
        works = [l.estimate_mad for l in lots if l.category == "Travaux" and l.estimate_mad]
        out.append(OpenNotice(
            card, facts.deadline, facts.estimate_mad or (sum(works) or None), lots,
            open_place(card, card.objet), versions))
    return out


# --- buyers' plans -------------------------------------------------------------------

# The region's own local bodies are listed under the old region codes, two of which also covered
# provinces that are now elsewhere (Khouribga, Safi, Youssoufia).
_OLD_REGIONS = {"RGC": (), "RCO": ("khouribga",), "RDA": ("safi", "youssoufia")}
_REGION_WORDS = re.compile(
    r"\b(casa|casablanca|settat|jadida|jorf|berrechid|aberrechid|benslimane|nouaceur|nouasseur|mediouna|"
    r"mohamm[ae]dia|bennour|ain chock|ben msik|al fida|ain sbaa|hay hassani|my rchid|moulay rchid|bernoussi)\b")


@lru_cache(maxsize=1)
def _old_region_rows() -> list[dict]:
    extra = {p for ps in _OLD_REGIONS.values() for p in ps}
    return [r for r in _rows() if r["region_code"].zfill(2) == "06" or place_key(r["province"]) in extra]


def in_region(buyer: str, extra: list[str]) -> bool | None:
    """Is this buyer's plan about Casablanca-Settat? None = a local body whose name matched nothing."""
    path, _, name = buyer.partition(" - ")
    codes = [c.strip() for c in path.split("/")]
    if any(c in extra for c in codes[-1:]):
        return True
    if codes[0] in _OLD_REGIONS:
        away = _OLD_REGIONS[codes[0]]
        if not away:
            return True
        key = place_key(re.sub(r"\b(urbaine|rurale|territoriale)\b", " ", normalize_name(name)))
        if re.search(r"\b(province|conseil provincial)\b", normalize_name(name)):
            return not any(p in key for p in away)
        found, _ = _lookup(key, _old_region_rows())
        if not found:
            return None
        return any(place_key(r["province"]) not in away for r in found)
    if re.fullmatch(r"R[A-Z]+", codes[0]):
        return False        # local bodies of the other regions
    return bool(_REGION_WORDS.search(re.sub(r"[^a-z0-9]+", " ", normalize_name(name))))


_FIRST_PLAN_YEAR = 2026     # older plans are deferred, see docs/backlog/older-plans.md


def collect_plans(limit: int = 0) -> None:
    cfg = _cfg()
    plans_cfg, portal = cfg["plans"], Portal(cfg)
    this_year = _portal_now().year
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        have = {tuple(r) for r in conn.execute("SELECT org_acronyme, plan_id FROM tender_plan_files_raw").fetchall()}
        entries = []
        try:
            for year in range(max(this_year - 1, _FIRST_PLAN_YEAR), this_year + 2):     # last year's plans still get late changes
                html = portal.plans(year)
                if html is None:
                    print(f"=== Plans {year} === not offered by the portal yet or any more")
                    continue
                found = parse_plan_list(html)
                print(f"=== Plans {year} === {len(found)} listed for the whole country")
                entries += found
        except PortalBlocked as e:
            raise SystemExit(f"[STOP] {e}")
        conn.cursor().executemany(
            """INSERT INTO tender_plans_raw (org_acronyme, plan_id, year, buyer, list_html)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            [(e.org_acronyme, e.plan_id, e.year, e.buyer, e.html) for e in entries])
        # A changed plan is a new file with a new number, and the old one leaves the list: its last_seen stops here.
        conn.execute("""INSERT INTO tender_plans_seen SELECT org_acronyme, plan_id, fetched_at, fetched_at FROM tender_plans_raw
                        ON CONFLICT DO NOTHING""")
        conn.execute("""UPDATE tender_plans_seen s SET last_seen = now()
                        FROM unnest(%s::text[], %s::text[]) AS l (org, plan) WHERE (s.org_acronyme, s.plan_id) = (l.org, l.plan)""",
                     ([e.org_acronyme for e in entries], [e.plan_id for e in entries]))

        wanted = {e.plan_id: in_region(e.buyer, plans_cfg["extra_buyers"]) for e in entries}
        unsure = [e.buyer for e in entries if wanted[e.plan_id] is None]
        if unsure:      # fetched too: a wrong extra file is cheaper than a silent gap
            print(f"Local bodies not matched to a province, fetched anyway: {unsure}")
        todo = [e for e in entries if wanted[e.plan_id] is not False and (e.org_acronyme, e.plan_id) not in have]
        todo.sort(key=lambda e: e.size_mb)      # the portal can be very slow: a few huge scans must not hold up the rest
        print(f"{sum(v is not False for v in wanted.values())} from the region or the listed national buyers, "
              f"{len(todo)} new to download ({sum(e.size_mb for e in todo):.0f} MB)")
        n_failed = 0
        try:
            for e in tqdm(todo[:limit] if limit else todo):
                try:
                    content, name = portal.plan_file(e.org_acronyme, e.plan_id)
                except requests.RequestException as err:
                    n_failed += 1
                    tqdm.write(f"  [WARN] {e.buyer}: {err}")
                    continue
                if not content or content.lstrip()[:1] == b"<":
                    n_failed += 1       # an HTML page instead of the file
                    tqdm.write(f"  [WARN] {e.buyer}: no file returned")
                    continue
                conn.execute(
                    """INSERT INTO tender_plan_files_raw (org_acronyme, plan_id, file_name, content, sha256)
                       VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (e.org_acronyme, e.plan_id, name, content, _sha(content)))
        except PortalBlocked as e:
            print(f"[STOP] {e}")
        print(f"Done. {n_failed} failed and will be retried.")


# --- report ----------------------------------------------------------------------------

def _file_kinds(name: str, content: bytes) -> list[str]:
    office = any(m in content for m in (b"word/document.xml", b"xl/workbook.xml"))
    if content.startswith(b"PK") and not office:      # is_zipfile() also accepts some PDFs
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            return [_classify(m, z.read(m), "in zip: ") for m in z.namelist() if not m.endswith("/")]
    return [_classify(name, content)]


def report() -> None:
    with pg.connect() as conn:
        notices = open_notices(conn)
        n_plans = conn.execute("SELECT count(*) FROM tender_plans_raw").fetchone()[0]
        files = conn.execute("SELECT file_name, content FROM tender_plan_files_raw").fetchall()

    known = [n for n in notices if n.estimate_mad]
    print(f"Open consultations: {len(notices)}; with a buyer's estimate: {len(known)}, "
          f"{sum(n.estimate_mad for n in known) / 1e6:,.1f}M MAD")
    if notices:
        print("Place:", dict(Counter(n.place.outcome for n in notices).most_common()))
        months, provinces = defaultdict(list), defaultdict(list)
        for n in notices:
            months[f"{n.deadline:%Y-%m}" if n.deadline else "?"].append(n.estimate_mad or 0)
            provinces[n.card.places].append(n.estimate_mad or 0)
        print("By bid deadline:")
        for m, v in sorted(months.items()):
            print(f"  {m}  {len(v):4d}  {sum(v) / 1e6:9,.1f}M")
        print("By place of execution:")
        for p, v in sorted(provinces.items(), key=lambda kv: -sum(kv[1]))[:12]:
            print(f"  {len(v):4d}  {sum(v) / 1e6:9,.1f}M  {p[:80]}")
        print("Largest:")
        for n in sorted(known, key=lambda n: -n.estimate_mad)[:10]:
            print(f"  {n.estimate_mad / 1e6:9,.1f}M  {n.deadline:%Y-%m-%d}  {n.place.name or n.card.places}  "
                  f"{n.card.buyer[:50]} | {n.card.objet[:110]}")
    print(f"\nPlans listed: {n_plans}; files stored: {len(files)}")
    for kind, k in Counter(k for name, c in files for k in _file_kinds(name or "", c)).most_common():
        print(f"  {kind}: {k}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plans", action="store_true", help="collect buyers' plans instead of open consultations")
    ap.add_argument("--limit", type=int, default=0, help="max new items to fetch (0 = all)")
    ap.add_argument("--report", action="store_true", help="print what is stored")
    args = ap.parse_args()
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    if args.report:
        report()
    elif args.plans:
        collect_plans(args.limit)
    else:
        collect_open(args.limit)
