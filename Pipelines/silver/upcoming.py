"""Silver rows for what is coming: open notices with their lots, buyers' plans, and planned contracts.

Bronze = tender_open_raw, tender_open_seen, tender_plans_raw, tender_plan_files_raw, tender_plan_tables and
tender_plan_items; they are only read here. The rules for one plan line are in silver/plan_lines.py; what a person
read on a page is in seed/plan_corrections.csv. Run through silver.build. No LLM, no network.
"""

import csv
import re
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

from common.names import normalize_name
from seed.match import Match, match_commune
from silver import plan_lines as rules
from silver import plan_versions as versions
from silver.awards import _same_title
from tenders.parser import detail_title, parse_list_page, parse_lots, parse_open_card, parse_plan_list, small_firms
from tenders.plan_items import VERSION as ITEMS_VERSION
from tenders.plan_links import Notice, Planned, _provinces, buyer_key
from tenders.plan_places import buyer_area, plan_place
from tenders.plan_tables import VERSION as TABLES_VERSION
from tenders.upcoming import _cfg, open_place

CORRECTIONS = Path(__file__).parents[1] / "seed" / "plan_corrections.csv"
FIELDS = {"year": int, "estimate": float, "category": str, "object": str, "joins": int, "repeats": str,
          "small_firms": {"yes": True, "no": False}.__getitem__,
          "project": str, "heading": {"yes": True}.__getitem__}
MAROC = ZoneInfo("Africa/Casablanca")


class Buyers:
    """silver.buyers, shared by awards, open notices and plans: the same body gets the same row under each spelling."""

    def __init__(self, rows: list[tuple]):
        self.rows = {r[0]: r for r in rows}
        self.national = frozenset(_cfg()["plans"]["extra_buyers"])
        self.by_key = {self._key(r[1], r[2]): r[0] for r in rows}

    @staticmethod
    def _key(org: str, name: str) -> tuple[str, str]:
        key = buyer_key(org, name)
        return key if key[1] != "anep" else (org, normalize_name(name))      # its offices are different buyers

    def of_notice(self, org: str, name: str, provinces: list[str]) -> str:
        m = match_commune(None, provinces, "", name)
        own = re.match(r"(?i)(?:commune|arrondissement|municipalit)", name) and (m.how or "").startswith("buyer is")
        return self._get(org, name, m.code if own else None)

    def of_plan(self, org: str, listed: str) -> str:
        name = listed.partition(" - ")[2] or listed
        own, _ = buyer_area(listed, self.national)
        return self._get(org, name, own.code if own and re.match(r"(?i)(?:commune|arrondissement|municipalit)", name) else None)

    def _get(self, org: str, name: str, code: str | None) -> str:
        key = self._key(org, name)
        if key not in self.by_key:
            buyer_id = f"{org}:{normalize_name(name)}"
            self.rows[buyer_id], self.by_key[key] = (buyer_id, org, name, code), buyer_id
        return self.by_key[key]


def _place(m: Match) -> tuple:
    return m.code, m.name, m.kind if m.code else m.outcome, m.how


def _clean(text: str | None) -> str | None:
    """Without direction marks and doubled spaces."""
    return " ".join(re.sub(r"[\u200e\u200f\u202a-\u202e]", "", text).split()) or None if text else None


# --- open notices --------------------------------------------------------------------------

def open_rows(conn, buyers: Buyers, tenders: list[tuple], out: dict[str, list]) -> list[tuple[str, Notice]]:
    """Fills open_notices and open_lots; returns each notice as the plan matcher wants it."""
    results = defaultdict(list)         # (buyer, reference) -> [(tender_id, title)]
    ref_key = lambda r: re.sub(r"[^a-z0-9/]", "", normalize_name(r or ""))  # noqa: E731
    for t in tenders:
        results[(t[1], ref_key(t[2]))].append((t[0], t[3]))
    listed = conn.execute("SELECT max(last_seen) FROM tender_open_seen").fetchone()[0]
    versions = defaultdict(list)
    for org, ref, *rest in conn.execute(
            """SELECT o.org_acronyme, o.ref_consultation, o.list_html, o.detail_html, o.lots_html, s.first_seen, s.last_seen
               FROM tender_open_raw o LEFT JOIN tender_open_seen s USING (org_acronyme, ref_consultation)
               ORDER BY o.org_acronyme, o.ref_consultation::bigint, o.fetched_at"""):
        versions[(org, ref)].append(rest)
    found = []
    for (org, ref), rows in versions.items():
        card_html, detail, lots_html, first_seen, last_seen = rows[-1]
        card, facts = parse_list_page(f"<div>{card_html}</div>")[0], parse_open_card(card_html)
        title, online = detail_title(detail)
        title = title or card.objet
        lots = parse_lots(lots_html) if lots_html else []
        total = sum(l.estimate_mad or 0 for l in lots if l.category == "Travaux")
        estimate = facts.estimate_mad or total or None
        ended = facts.deadline and listed and facts.deadline <= listed.astimezone(MAROC).replace(tzinfo=None)
        status = "closed" if ended else "open" if last_seen == listed else "withdrawn"
        buyer_id = buyers.of_notice(org, card.buyer, card.places.split(","))
        result = next((i for i, t in results[(buyer_id, ref_key(card.reference))] if ref_key(card.reference) and _same_title(t, title)), None)
        key = f"{org}:{ref}"
        out["open_notices"].append((
            key, buyer_id, card.reference, title, card.procedure, status, online and online.date(), facts.deadline,
            parse_open_card(rows[0][0]).deadline, estimate,
            None if not estimate else "notice" if facts.estimate_mad else "sum_of_lots",
            *_place(open_place(card, title)), card.places, result, first_seen, last_seen, small_firms(detail)))
        out["open_lots"] += [(key, i, l.title, l.category, l.estimate_mad) for i, l in enumerate(lots, 1)]
        found.append((key, Notice("open", org, ref, card.buyer, title, online and online.date(), _provinces(card.places), estimate)))
    return found


# --- plans ----------------------------------------------------------------------------------

def _corrections() -> dict[tuple[str, str], list[dict]]:
    out = defaultdict(list)
    with CORRECTIONS.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["field"] not in FIELDS:
                raise ValueError(f"plan_corrections.csv: unknown field {r['field']}")
            out[(r["org_acronyme"], r["plan_id"])].append(r)
    return out


def plan_rows(conn, buyers: Buyers, out: dict[str, list], review: dict[str, list]) -> tuple[list[Planned], dict[str, str]]:
    """Fills plans and planned_contracts. Returns the usable lines as the matcher wants them, each contract once in its
    newest version, and for the older ones the id of that version."""
    items = defaultdict(list)
    for org, plan, *rest in conn.execute(
            """SELECT org_acronyme, plan_id, item, member, page, budget_year, category, section, object, nature, place, procedure,
                      estimate_text, estimate::float, estimate_label, period_text, month_from, month_to, period_label, reserved_text, engine
               FROM tender_plan_items WHERE version = %s ORDER BY org_acronyme, plan_id, item""", (ITEMS_VERSION,)):
        items[(org, plan)].append(rest)
    tables = defaultdict(set)           # pages with a table long enough to hold contracts
    for org, plan, member, page in conn.execute(
            """SELECT DISTINCT org_acronyme, plan_id, member, page FROM tender_plan_tables, jsonb_array_elements(blocks) b
               WHERE version = %s AND jsonb_array_length(coalesce(b -> 'table', '[]')) >= 5
                 AND jsonb_array_length(b -> 'table' -> 0) >= 3""", (TABLES_VERSION,)):
        tables[(org, plan)].add((member, page))
    lines = [(r[6], r[18] == "tesseract") for rs in items.values() for r in rs]
    words = rules.vocabulary([t for t, ocr in lines if not ocr], [t for t, ocr in lines if ocr])
    fixes, planned, held = _corrections(), [], []
    for org, plan, year, buyer, list_html, file_name, first_seen, last_seen in conn.execute(
            """SELECT p.org_acronyme, p.plan_id, p.year, p.buyer, p.list_html, f.file_name, s.first_seen, s.last_seen
               FROM tender_plans_raw p JOIN tender_plan_files_raw f USING (org_acronyme, plan_id)
                    LEFT JOIN tender_plans_seen s USING (org_acronyme, plan_id)
               ORDER BY p.org_acronyme, p.plan_id::bigint""").fetchall():
        key, buyer_id, rows = f"{org}:{plan}", buyers.of_plan(org, buyer), items[(org, plan)]
        entry = next(iter(parse_plan_list(f"<table>{list_html}</table>")), None)
        read = conn.execute("SELECT 1 FROM tender_plan_tables WHERE (org_acronyme, plan_id) = (%s, %s) LIMIT 1", (org, plan)).fetchone()
        unread = len(tables[(org, plan)] - {(r[1], r[2]) for r in rows})
        published = entry.published_at.date() if entry and entry.published_at else None
        version = versions.Plan(key, buyer_id, year, published or first_seen and first_seen.date(), first_seen, last_seen)
        held.append(version)
        out["plans"].append((key, buyer_id, year, published, file_name,
                             "read" if rows else "no_lines" if read else "not_read", len(rows), unread))
        if unread or not rows:
            review["plans with pages that gave no line"].append(f"{key} {buyer[:70]}: {unread} pages, {len(rows)} lines read")
        mine = fixes.pop((org, plan), [])
        texts = {r[0]: r[6] for r in rows}
        tails = {int(f["value"]): texts.get(int(f["item_from"])) for f in mine if f["field"] == "joins"}      # rows a page break cut in two
        if lost := tails.keys() - texts.keys():
            raise ValueError(f"plan_corrections.csv joins lines of {key} that do not exist: {sorted(lost)}")
        for (item, _, _, budget_year, heading, project, obj, nature, place, procedure, est_text, est, est_label,
             per_text, m_from, m_to, per_label, reserved, engine) in rows:
            hand = {f["field"]: FIELDS[f["field"]](f["value"]) for f in mine if int(f["item_from"]) <= item <= int(f["item_to"])}
            ocr = engine == "tesseract"
            if tails.get(item):
                obj = f"{obj} {tails[item]}"
            obj, project, place = hand.get("object") or _clean(obj) or "", hand.get("project") or _clean(project), _clean(place)
            obj, project = (rules.join_broken(t, words) if t else t for t in (obj, project))
            category, cat_rule = rules.category(heading, nature, obj)
            m_from, m_to, m_rule = rules.period(per_text, est_text, m_from, m_to, budget_year)
            line_year, y_rule = rules.launch_year(budget_year, m_from, per_text, est_text, m_rule)
            amount, status, rule = rules.estimate(est_text, est, est_label, ocr)
            if "category" in hand:
                category, cat_rule = hand["category"], "by_hand"
            if "year" in hand:
                line_year, y_rule = hand["year"], "by_hand"
            if "estimate" in hand:
                amount, status, rule = hand["estimate"], rules.CONFIRMED, "by_hand"
            problem = rules.issue(obj, project, buyer.partition(" - ")[2], ocr and "object" not in hand, words)
            problem = "row_cut" if "joins" in hand else "repeated" if "repeats" in hand else "heading" if "heading" in hand else problem
            planned_id = f"{key}:{item}"
            out["planned_contracts"].append((
                planned_id, key, buyer_id, obj, project, problem, category, cat_rule, line_year, y_rule, m_from, m_to, m_rule,
                rules.period_kind(per_label) if m_from else None, rules.procedure(procedure),
                hand.get("small_firms", rules.small_firms(reserved)),
                amount, status, rule, _clean(est_text), *_place(plan_place(buyer, place, project, obj, buyers.national)), place, ocr))
            if ocr and status == rules.SINGLE and (amount or 0) >= 20e6 and not problem:
                review["large estimates read once on a scan"].append(f"{planned_id} {amount:,.0f}  {est_text}  {obj[:80]}")
            if not problem:
                version.lines.append(versions.line(out["planned_contracts"][-1], year, version.since))
                planned.append(Planned((org, plan, item), buyer, line_year or year, category, project, obj, place, amount, m_from, m_to))
        if unused := [f for f in mine if not any(int(f["item_from"]) <= r[0] <= int(f["item_to"]) for r in rows)]:
            raise ValueError(f"plan_corrections.csv names lines that do not exist: {unused}")
    if any(fixes.values()):
        raise ValueError(f"plan_corrections.csv names plans that do not exist: {[k for k, v in fixes.items() if v]}")
    newest = _add_versions(conn, held, out, review)
    return [i for i in planned if ":".join(map(str, i.key)) not in newest], newest


def _add_versions(conn, held: list[versions.Plan], out: dict[str, list], review: dict[str, list]) -> dict[str, str]:
    """Completes the rows of plans and planned_contracts with their versions."""
    review["plans replaced by a newer file"] += versions.link(held)
    # The newer file is listed but we do not have it: the lines we hold stay in force until we do.
    review["plans replaced by a file we could not download"] += [f"{org}:{old} {buyer[:70]}: now {new}" for org, old, new, buyer in conn.execute(
        """SELECT o.org_acronyme, o.plan_id, n.plan_id, o.buyer
           FROM tender_plans_raw o JOIN tender_plan_files_raw USING (org_acronyme, plan_id) JOIN tender_plans_seen os USING (org_acronyme, plan_id)
                JOIN tender_plans_raw n ON (n.org_acronyme, n.buyer, n.year) = (o.org_acronyme, o.buyer, o.year)
                JOIN tender_plans_seen ns ON (ns.org_acronyme, ns.plan_id) = (n.org_acronyme, n.plan_id) AND ns.first_seen > os.last_seen
           WHERE NOT EXISTS (SELECT 1 FROM tender_plan_files_raw f WHERE (f.org_acronyme, f.plan_id) = (n.org_acronyme, n.plan_id))""")]
    latest = dict(conn.execute("SELECT year, max(last_seen) FROM tender_plans_raw JOIN tender_plans_seen USING (org_acronyme, plan_id) GROUP BY 1").fetchall())
    plan, line = {p.key: p for p in held}, {x.id: x for p in held for x in p.lines}
    out["plans"] = [(*r, p.first_seen, p.last_seen, p.last_seen and p.last_seen == latest[p.year], p.version_no, p.replaces, p.replaces_how)
                    for r in out["plans"] for p in [plan[r[0]]]]
    out["planned_contracts"] = [
        (*r, x.valid_from, x.valid_to, x.end_reason, x.previous_id, x.next_id, x.changes) if (x := line.get(r[0])) else
        (*r, plan[r[1]].since, None, None, None, None, None) for r in out["planned_contracts"]]
    return versions.newest(held)


# --- report --------------------------------------------------------------------------------

def report(conn) -> None:
    q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    row = lambda sql: ", ".join(f"{a} {b}" for a, b in q(sql))  # noqa: E731
    print("\n=== Silver open notices ===")
    for s, n, e, total in q("SELECT status, count(*), count(estimate_mad), sum(estimate_mad) FROM silver.open_notices GROUP BY 1 ORDER BY 2 DESC"):
        print(f"  {s:10} {n:4}  with an estimate {e:4}  {float(total or 0) / 1e6:10,.1f} M MAD")
    print("  place: " + row("SELECT place_level, count(*) FROM silver.open_notices GROUP BY 1 ORDER BY 2 DESC"))
    print("  result already published:", q("SELECT count(tender_id) FROM silver.open_notices")[0][0])
    print("\n=== Silver plans ===")
    print("  plans: " + row("SELECT status, count(*) FROM silver.plans GROUP BY 1 ORDER BY 2 DESC")
          + f"; pages that gave no line: {q('SELECT sum(pages_unread) FROM silver.plans')[0][0]}")
    print("  versions: {} plans no longer listed, {} replaced by a newer file; lines updated {}, dropped {}".format(*q(
        """SELECT count(*) FILTER (WHERE NOT listed), count(replaces), (SELECT count(*) FROM silver.planned_contracts WHERE end_reason = 'updated'),
                  (SELECT count(*) FROM silver.planned_contracts WHERE end_reason = 'dropped') FROM silver.plans""")[0]))
    print("  lines: " + row("SELECT coalesce(issue, 'usable'), count(*) FROM silver.planned_contracts GROUP BY 1 ORDER BY 2 DESC"))
    print("  in force, by category: " + row("SELECT coalesce(category, '?'), count(*) FROM silver.planned_contracts WHERE issue IS NULL AND valid_to IS NULL GROUP BY 1 ORDER BY 2 DESC"))
    print("  in force, by year: " + row("SELECT coalesce(year::text, '?'), count(*) FROM silver.planned_contracts WHERE issue IS NULL AND valid_to IS NULL GROUP BY 1 ORDER BY 1"))
    print("  estimates: " + row("SELECT estimate_status, count(*) FROM silver.planned_contracts GROUP BY 1 ORDER BY 2 DESC"))
    n, e, total = q("""SELECT count(*), count(estimate_mad), sum(estimate_mad) FROM silver.planned_contracts
                       WHERE issue IS NULL AND valid_to IS NULL AND category = 'travaux' AND place_level NOT IN ('outside_region', 'national')""")[0]
    print(f"  works in Casablanca-Settat: {n}, {e} with an estimate, {float(total or 0) / 1e6:,.1f} M MAD")
