"""Silver rows for bid openings: who bid on each lot, at what price, and the committee's provisional choice.

Bronze = tender_openings_raw, tender_opening_files_raw and tender_opening_extractions, read with the current rules of
tenders/openings_extract.py. Only lots that pass every check are kept; openings.lots_left_out counts the others. The
choice is provisional: the award is in silver.lots. Run through silver.build. No LLM, no network.
"""

import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from common.names import normalize_name
from silver.awards import _same_title
from silver.companies import company_key, load_aliases, look_alikes, resolve, split_winner
from silver.upcoming import Buyers, _place
from tenders.extract import parse_day
from tenders.openings_extract import _price, _stored, usable
from tenders.parser import detail_title, parse_list_page
from tenders.upcoming import open_place

TABLES = ("bid_companies", "bids", "opening_lots", "openings")
PROVEN = "same tender and price, winner named differently (merge or keep apart in company_aliases.csv)"


def _ref_key(reference: str | None) -> str:
    return re.sub(r"[^a-z0-9/]", "", normalize_name(reference or ""))


def _by_reference(rows: list[tuple], key: int, reference: int, title: int) -> dict:
    out = defaultdict(list)
    for r in rows:
        out[r[1], _ref_key(r[reference])].append((r[key], r[title]))
    return out


def _linked(known: dict, buyer_id: str, reference: str, title: str) -> str | None:
    """The one tender or notice with the same buyer, reference and title; none when several fit."""
    found = {i for i, t in known[buyer_id, _ref_key(reference)] if _same_title(t, title)} if _ref_key(reference) else set()
    return found.pop() if len(found) == 1 else None


def opening_rows(conn, buyers: Buyers, out: dict[str, list], review: dict[str, list]) -> None:
    """Fills openings, opening_lots, bids and bid_companies, and adds the bidders to companies and company_names."""
    results, notices = _by_reference(out["tenders"], 0, 2, 3), _by_reference(out["open_notices"], 0, 2, 3)
    same, different = load_aliases()
    read = _stored(conn, None)
    publications = defaultdict(list)        # the same file put online twice is one opening
    for org, ref, list_html, detail_html, files in conn.execute(
            """SELECT o.org_acronyme, o.ref_consultation, o.list_html, o.detail_html, array_agg(DISTINCT f.sha256 ORDER BY f.sha256)
               FROM tender_openings_raw o JOIN tender_opening_files_raw f USING (org_acronyme, ref_consultation)
               GROUP BY 1, 2, 3, 4 ORDER BY o.org_acronyme, o.ref_consultation::bigint"""):
        if (org, ref) in read:
            card = parse_list_page(f"<div>{list_html}</div>")[0]
            publications[org, normalize_name(card.buyer), tuple(files)].append((ref, card, detail_html))
    spellings: dict[str, Counter] = defaultdict(Counter)
    for (org, *_), group in publications.items():
        ref, card, detail_html = max(group, key=lambda g: (sum(usable(read[org, g[0]], l) for l in read[org, g[0]]["lots"]), int(g[0])))
        result = read[org, ref]
        title, online = detail_title(detail_html)
        title, key = title or card.objet, f"{org}:{ref}"
        kept = [(i, l) for i, l in enumerate(result["lots"], 1) if usable(result, l)]
        buyer_id = buyers.of_notice(org, card.buyer, card.places.split(","))
        out["openings"].append((
            key, buyer_id, card.reference, title, card.procedure, parse_day(result["opening_date"]) if result["opening_grounded"] else None,
            online and online.date(), *_place(open_place(card, title)), card.places,
            _linked(results, buyer_id, card.reference, title), _linked(notices, buyer_id, card.reference, title),
            len(result["lots"]) - len(kept)))
        for lot_no, lot in kept:
            tax = {"TTC": True, "HT": False}.get(lot["price_basis"])
            out["opening_lots"].append((key, lot_no, lot["lot"], lot["outcome"], tax, lot["estimate"], lot["reference_price"], len(lot["bids"])))
            for bid_no, bid in enumerate(lot["bids"], 1):
                names, joint = split_winner(bid["bidder"])
                out["bids"].append((key, lot_no, bid_no, bid["bidder"], bid["status"], bid["price_offered"], bid["price_checked"],
                                    _price(bid), joint, len(names)))
                for member_no, name in enumerate(names, 1):
                    name = " ".join(re.sub(r"\(\s*\)", " ", name).split())
                    company = resolve(company_key(name), same)
                    spellings[company][name] += 1
                    out["bid_companies"].append((key, lot_no, bid_no, member_no, company, name))
    # Winners of awards keep the name they have; bidders seen only here are added.
    known, named = {c[0]: c[1] for c in out["companies"]}, {n[0] for n in out["company_names"]}
    added = {c: min(names, key=lambda x: (-names[x], len(x), x)) for c, names in spellings.items() if c not in known}
    out["companies"] += [(c, name, "candidate") for c, name in added.items()]
    out["company_names"] += [(x, c, "same_key" if company_key(x) == c else "approved_alias")
                             for c, names in spellings.items() for x in names if x not in named]
    best = known | added
    review[PROVEN] = _same_award(out, best, different)
    review["look-alike companies among bidders"] = [f"{r}  {best[a]}  |  {best[b]}" for r, a, b in look_alikes(list(best), different)
                                                    if a in added or b in added]


def _same_award(out: dict[str, list], best: dict[str, str], different: set[frozenset[str]]) -> list[str]:
    """Winners named differently in the opening and in the award of the same tender at the same price: most likely one firm."""
    awarded = defaultdict(list)             # tender_id -> [(lot_no, amount)]
    for lot in out["lots"]:
        if lot[3] == "awarded" and lot[4]:
            awarded[lot[0]].append((lot[1], float(lot[4])))
    winners, chosen = defaultdict(set), defaultdict(set)
    for w in out["lot_winners"]:
        winners[w[0], w[1]].add(w[2])
    for b in out["bid_companies"]:
        chosen[b[0], b[1], b[2]].add(b[4])
    tender_of = {o[0]: o[12] for o in out["openings"] if o[12]}
    found = []
    for opening, lot_no, bid_no, _, status, _, _, price, *_ in out["bids"]:
        if status != "chosen" or not price or opening not in tender_of:
            continue
        lots = [n for n, amount in awarded[tender_of[opening]] if abs(amount - price) < 1]
        if len(lots) != 1:                  # two lots at one price prove nothing
            continue
        a, b = chosen[opening, lot_no, bid_no], winners[tender_of[opening], lots[0]]
        only_a, only_b = sorted(a - b), sorted(b - a)
        if not only_a or not only_b or any(frozenset((x, y)) in different for x in only_a for y in only_b):
            continue
        alike = SequenceMatcher(None, "".join(only_b), "".join(only_a)).ratio()
        found.append(f"{alike:.2f}  {' + '.join(best[x] for x in only_a)}  |  {' + '.join(best[x] for x in only_b)}"
                     f"  (award {tender_of[opening]} lot {lots[0]}, {price:,.2f} MAD)")
    return sorted(found, reverse=True)


def report(conn) -> None:
    q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    print("\n=== Silver bid openings ===")
    for t in reversed(TABLES):
        print(f"  {t:15} {q(f'SELECT count(*) FROM silver.{t}')[0][0]}")
    left, results, notices = q("SELECT coalesce(sum(lots_left_out), 0), count(tender_id), count(notice_id) FROM silver.openings")[0]
    print(f"Lots left out because a check failed: {left}. Openings whose result is known: {results}; seen as an open notice: {notices}")
    print("Lots by provisional outcome: " + ", ".join(f"{o} {n}" for o, n in q(
        "SELECT outcome, count(*) FROM silver.opening_lots GROUP BY 1 ORDER BY 2 DESC")))
    print("Bids by status: " + ", ".join(f"{s} {n} ({p} with a price)" for s, n, p in q(
        "SELECT status, count(*), count(price_mad) FROM silver.bids GROUP BY 1 ORDER BY 2 DESC")))
