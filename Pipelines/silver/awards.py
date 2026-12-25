"""
Build the silver layer for awards: one row per tender, lot, winner, company and buyer, cleaned and linked.

Bronze = the tables written by tenders.pipeline, tenders.ocr and tenders.extract; they are only read here. Silver is
rebuilt whole in one transaction from bronze and the hand-kept CSVs (seed/award_corrections.csv,
seed/company_aliases.csv), so the same input always gives the same tables. No LLM, no network.

Usage:
    cd Pipelines
    uv run python -m silver.awards              # rebuild, then print the report
    uv run python -m silver.awards --report     # counts and totals of the stored tables
    uv run python -m silver.awards --review     # rebuild, then list what a person should look at
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from common.names import normalize_name
from db import pg
from seed.match import match_commune
from silver import amounts
from silver.companies import acronym_pairs, company_key, load_aliases, look_alikes, resolve, split_winner
from tenders.extract import PROMPT_VERSION, _llm_cfg, parse_day, settled_lots
from tenders.parser import detail_title, parse_list_page

CORRECTIONS = Path(__file__).parents[1] / "seed" / "award_corrections.csv"
TABLES = ("lot_winners", "company_names", "companies", "lots", "tender_notices", "tenders", "buyers")
SAME_TITLE = 0.9


@dataclass
class Notice:
    org: str
    ref: str
    buyer: str
    reference: str
    title: str
    procedure: str
    provinces: list[str]
    published: date | None
    result: dict | None
    text: str
    files: frozenset[str]                               # sha256 of its files
    lots: list[dict] = field(default_factory=list)      # settled lots + "amount" (amounts.Amount) + "members"

    @property
    def awarded(self) -> list[dict]:
        return [l for l in self.lots if l["outcome"] == "awarded"]


def _corrections() -> dict[tuple[str, str, int], dict]:
    with CORRECTIONS.open(encoding="utf-8") as f:
        return {(r["org_acronyme"], r["ref_consultation"], int(r["lot_no"])): r for r in csv.DictReader(f)}


def _real_lots(lots: list[dict]) -> list[dict]:
    """A notice with a single lot sometimes gets it twice: drop the copy, or the empty lot beside the award."""
    if not any("unique" in normalize_name(l["lot"] or "") for l in lots):
        return lots
    kept: list[dict] = []
    if any(l["outcome"] == "awarded" and l["winner"] for l in lots):
        lots = [l for l in lots if l["winner"] or l["amount_mad"]]
    for l in lots:
        if not any(l["outcome"] == k["outcome"] and l["amount_mad"] == k["amount_mad"]
                   and (l["amount_mad"] or l["winner"] == k["winner"]) for k in kept):       # same amount: spelling may differ
            kept.append(l)
    return kept


def load_bronze(conn, same: dict[str, str]) -> list[Notice]:
    rows = conn.execute(
        """
        SELECT n.org_acronyme, n.ref_consultation, n.list_html, n.detail_html, e.result,
               (SELECT string_agg(t.text, E'\n\n' ORDER BY d.id_avis, t.member, t.page)
                FROM tender_documents_raw d
                JOIN tender_document_text_best t ON t.org_acronyme = d.org_acronyme AND t.id_avis = d.id_avis
                WHERE d.org_acronyme = n.org_acronyme AND d.ref_consultation = n.ref_consultation),
               (SELECT array_agg(d.sha256) FROM tender_documents_raw d
                WHERE d.org_acronyme = n.org_acronyme AND d.ref_consultation = n.ref_consultation)
        FROM tender_notices_raw n
        LEFT JOIN tender_extractions e ON e.org_acronyme = n.org_acronyme
             AND e.ref_consultation = n.ref_consultation AND e.model = %s AND e.prompt_version = %s
        ORDER BY n.org_acronyme, n.ref_consultation::bigint
        """, (_llm_cfg(None)["model"], PROMPT_VERSION)).fetchall()
    fixes, used, out = _corrections(), set(), []
    for org, ref, list_html, detail_html, result, text, files in rows:
        card = parse_list_page(f"<div>{list_html}</div>")[0]
        title, put_online = detail_title(detail_html)
        n = Notice(org, ref, card.buyer, card.reference, title or card.objet, card.procedure, card.places.split(","),
                   put_online.date() if put_online else None, result, text or "", frozenset(files or []))
        for i, lot in enumerate(_real_lots(settled_lots(result)) if result else [], start=1):
            fix = fixes.get((org, ref, i), {})
            if fix:
                used.add((org, ref, i))
                lot["winner"] = fix["winner"] or lot["winner"]
            if lot["outcome"] == "awarded":
                lot["amount"] = amounts.judge(lot, n.text, float(fix["amount_mad"]) if fix.get("amount_mad") else None)
                names, lot["is_group"] = split_winner(fix.get("winner") or lot.get("winner_printed") or lot["winner"]) \
                    if lot["winner"] else ([], False)
                lot["members"] = [(resolve(company_key(x), same), x) for x in names]
            n.lots.append(lot)
        out.append(n)
    if missing := set(fixes) - used:
        raise ValueError(f"award_corrections.csv names lots that do not exist: {sorted(missing)}")
    return out


# --- repeat publications ---------------------------------------------------------------

def _same_title(a: str, b: str) -> bool:
    a, b = normalize_name(a), normalize_name(b)
    return re.findall(r"\d+", a) == re.findall(r"\d+", b) and SequenceMatcher(None, a, b, autojunk=False).ratio() >= SAME_TITLE


def _winners_conflict(a: Notice, b: Notice) -> bool:
    """Both name winners and share none. Spelling differences are not a conflict."""
    ka, kb = ({k for l in n.awarded for k, _ in l["members"]} for n in (a, b))
    return bool(ka and kb) and not ka & kb and \
        SequenceMatcher(None, "|".join(sorted(ka)), "|".join(sorted(kb))).ratio() < 0.8


def group_notices(notices: list[Notice], review: dict[str, list]) -> list[list[Notice]]:
    """Publications of the same tender: same buyer, buyer's reference and title, and no conflicting winner."""
    by_ref = defaultdict(list)
    for n in notices:
        by_ref[(n.org, normalize_name(n.buyer), re.sub(r"[^a-z0-9/]", "", normalize_name(n.reference)))].append(n)
    groups = []
    for key, members in by_ref.items():
        found: list[list[Notice]] = []
        for n in members:
            for g in found:
                if key[2] and all(_same_title(n.title, m.title) for m in g):
                    if not any(_winners_conflict(n, m) for m in g):
                        g.append(n)
                        break
                    review["same reference, different winners"].append(f"{n.org}/{g[0].ref} and {n.ref} ({n.reference})")
            else:
                found.append([n])
        groups += found
    return groups


def _source(group: list[Notice]) -> Notice:
    """The publication to use: the latest that was extracted; among those of one day, the best-supported amounts."""
    def rank(n: Notice):
        return (n.result is not None, n.published or date.min,
                sum(l["amount"].status == amounts.CONFIRMED for l in n.awarded), int(n.ref))
    return max(group, key=rank)


# --- build -----------------------------------------------------------------------------

def build(conn) -> dict[str, list]:
    review: dict[str, list] = defaultdict(list)
    same, different = load_aliases()
    notices = load_bronze(conn, same)
    out: dict[str, list[tuple]] = {t: [] for t in TABLES}
    buyers: dict[str, tuple] = {}
    spellings: dict[str, Counter] = defaultdict(Counter)
    for group in group_notices(notices, review):
        src = _source(group)
        tender_id = f"{src.org}:{min(int(n.ref) for n in group)}"
        buyer_id = f"{src.org}:{normalize_name(src.buyer)}"
        if buyer_id not in buyers:
            m = match_commune(None, src.provinces, "", src.buyer)
            own = re.match(r"(?i)(?:commune|arrondissement|municipalit)", src.buyer) and (m.how or "").startswith("buyer is")
            buyers[buyer_id] = (buyer_id, src.org, src.buyer, m.code if own else None)
        r = src.result
        place = match_commune(r["locality"] if r and r["locality_grounded"] else None, src.provinces,
                              f"{src.title}\n{src.text}", src.buyer, src.title)
        outcomes = {l["outcome"] for l in src.lots}
        outcome = next((o for o in ("awarded", "unclear", "cancelled", "unsuccessful") if o in outcomes),
                       "unclear" if r else "not_extracted")
        dates = [n.published for n in group if n.published]
        opening = next((d for l in src.lots if l.get("opening_grounded") and (d := parse_day(l["opening_date"]))), None)
        out["tenders"].append((
            tender_id, buyer_id, src.reference, src.title, src.procedure, outcome, r["is_construction_works"] if r else None,
            opening, min(dates, default=None), max(dates, default=None), place.code, place.name,
            place.kind if place.code else place.outcome, place.how, r["locality"] if r else None))
        if len({bool(n.awarded) for n in group if n.result}) > 1:
            review["publications differ on whether it was awarded (latest used)"].append(f"{tender_id} ({src.reference})")
        for n in group:
            out["tender_notices"].append((n.org, n.ref, tender_id, n.published, n is src))
        repeats = [n for n in group if n is not src and not n.files & src.files and len(n.lots) == len(src.lots)]
        for i, lot in enumerate(src.lots):
            a = None
            if lot["outcome"] == "awarded":
                a = amounts.reconcile(lot["amount"], [n.lots[i]["amount"] for n in repeats if n.lots[i]["outcome"] == "awarded"])
                if a.status in (amounts.REJECTED, amounts.MISSING) or a.rule in ("publications_disagree", "arabic_order") \
                        or (a.status == amounts.SINGLE and (a.value or 0) > 20e6):
                    review["amounts to read on the scan"].append(
                        f"{src.org}/{src.ref} lot {i + 1}: {a.status} ({a.rule}), read {lot['amount_mad']}, {lot['winner']}")
                if lot["is_group"] and len(lot["members"]) == 1:
                    review["joint bids not split"].append(f"{src.org}/{src.ref}: {lot['winner_printed']}")
                if not lot["winner"]:
                    review["awarded without a winner"].append(f"{src.org}/{src.ref} lot {i + 1}")
            out["lots"].append((
                tender_id, i + 1, lot["lot"], lot["outcome"], a and a.value, lot.get("amount_min_mad") if a and a.value else None,
                lot.get("amount_includes_tax"), lot.get("amount_other_currency"), a and a.status, a and a.rule, lot["amount_mad"]))
            if not a:
                continue
            for j, (company, name) in enumerate(lot["members"], start=1):
                spellings[company][name] += 1
                out["lot_winners"].append((tender_id, i + 1, company, j, lot["is_group"], len(lot["members"]), name,
                                           lot.get("winner_printed")))
    out["buyers"] = list(buyers.values())
    for company, names in spellings.items():
        best = min(names, key=lambda x: (-names[x], len(x), x))
        out["companies"].append((company, best, "candidate"))
        out["company_names"] += [(x, company, "same_key" if company_key(x) == company else "approved_alias") for x in names]
    best = {c: n for c, n, _ in out["companies"]}
    review["look-alike companies"] = [f"{r}  {best[a]}  |  {best[b]}" for r, a, b in look_alikes(list(best), different)]
    review["short name in brackets is another company"] = [f"{best[a]}  |  {best[b]}" for a, b in acronym_pairs(best, different)]
    with conn.transaction():
        conn.execute("TRUNCATE " + ", ".join(f"silver.{t}" for t in TABLES))
        for t in reversed(TABLES[1:]):
            _insert(conn, t, out[t])
        _insert(conn, "lot_winners", out["lot_winners"])
    return review


def _insert(conn, table: str, rows: list[tuple]) -> None:
    if rows:
        with conn.cursor() as cur:
            cur.executemany(f"INSERT INTO silver.{table} VALUES ({', '.join(['%s'] * len(rows[0]))})", rows)


# --- report ----------------------------------------------------------------------------

def report(conn) -> None:
    q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    print("\n=== Silver awards ===")
    for t in reversed(TABLES):
        print(f"  {t:15} {q(f'SELECT count(*) FROM silver.{t}')[0][0]}")
    print("Tenders by outcome: " + ", ".join(f"{o} {n}" for o, n in q(
        "SELECT outcome, count(*) FROM silver.tenders GROUP BY 1 ORDER BY 2 DESC")))
    print("Awarded lots by amount:")
    for s, r, n, total in q("""SELECT amount_status, amount_rule, count(*), sum(amount_mad) FROM silver.lots
                               WHERE outcome = 'awarded' GROUP BY 1, 2 ORDER BY 1, 3 DESC"""):
        print(f"  {s:15} {r:26} {n:5}  {float(total or 0) / 1e6:12,.1f} M MAD")
    bronze, confirmed, both = q("""SELECT sum(amount_bronze), sum(amount_mad) FILTER (WHERE amount_status = 'confirmed'),
                                          sum(amount_mad) FROM silver.lots WHERE outcome = 'awarded'""")[0]
    print(f"Total: as extracted {float(bronze) / 1e6:,.1f} M, confirmed {float(confirmed) / 1e6:,.1f} M, "
          f"with single readings {float(both) / 1e6:,.1f} M MAD")
    print("Place of awarded tenders: " + ", ".join(f"{p} {n}" for p, n in q(
        "SELECT place_level, count(*) FROM silver.tenders WHERE outcome = 'awarded' GROUP BY 1 ORDER BY 2 DESC")))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="only print the counts of the stored tables")
    ap.add_argument("--review", action="store_true", help="rebuild, then list what a person should look at")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        if not args.report:
            todo = build(conn)
            for title, items in todo.items():
                print(f"{title}: {len(items)}")
                if args.review:
                    print("".join(f"  {x}\n" for x in items), end="")
        report(conn)
