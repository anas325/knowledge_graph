"""
Load the tender part of the graph from silver: buyers, tenders, lots, bidders, winners, places, types of works, plans, major projects.

The tender part is removed and written again on every run, so the graph always equals silver. Never touched: news (:Article, :Feed,
:Source, :Person), communes, provinces, regions, and companies that a news article mentions. Everything is read and checked before anything is removed;
if a run stops half way, run it again.

  (:Buyer)-[:ISSUED]->(:Tender)-[:LOCATED_IN]->(:Commune | :Province | :Region)      the most precise place known, one per tender
  (:Company)-[:WON]->(:Lot)-[:PART_OF]->(:Tender)-[:HAS_TYPE]->(:Sector)
  (:Company)-[:BID_ON {status, price_mad, bid_no}]->(:Lot)      from bid openings; status "chosen" is provisional, WON is the award
  (:Tender)-[:PLANNED_AS]->(:Tender {stage: "planned"})
  (:Tender)-[:BELONGS_TO]->(:Project)-[:PART_OF]->(:Project)      only the most precise project; the whole through PART_OF
  (:Project)-[:LOCATED_IN]->(:Commune | :Province), (:Project)-[:HAS_TYPE]->(:Sector)

A tender whose bids were opened and whose result we do not hold has stage "opened"; its lots have no amount.
Amounts sit on the lot, once, also for joint bids. Totals are computed in PostgreSQL, not here.

Usage:
    cd Pipelines
    uv run python -m silver.graph              # rebuild the tender part, then compare it with silver
    uv run python -m silver.graph --check      # only compare
"""

import argparse
import csv
import sys
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from psycopg.rows import dict_row

from common.names import normalize_name
from db import pg
from db.db import ensure_unique_constraints, get_graph
from silver.companies import company_key
from tenders.extract import PROMPT_VERSION
from tenders.openings_extract import PROMPT_VERSION as OPENING_VERSION

SECTORS = Path(__file__).parents[1] / "seed" / "sectors.csv"
PORTAL = "https://www.marchespublics.gov.ma/index.php?page=entreprise.EntrepriseDetailsConsultation&refConsultation={}&orgAcronyme={}"
BATCH = 500
OWN_NODES = ("Tender", "Lot", "Buyer", "Project")   # only this loader writes them
ON_THE_MAP = ("commune", "arrondissement", "prefecture_arrondissements")
REGION = "6"                                    # Casablanca-Settat: every call and result comes from a search on its provinces
# Place levels with no single commune or province: linked to the region, with the reason.
REGION_ONLY = {"region": "region or area named", "multi_place": "several places", "province_only": "several places",
               "none": "portal search area", "unmatched": "portal search area"}
IN_REGION = (*ON_THE_MAP, "province", "region", "multi_place")

# Share found right when read by hand (docs/journal). Anything not measured carries no confidence.
CONFIDENCE = {
    "winner": 0.95,             # 100 of 105 winners: 54/54, 28/31, 18/20
    "clear": 0.97,              # 74 of 76 links
    "likely": 0.79,             # 22 of 28 links
    "type": 0.95,               # 4 wrong types on 100 titles
    # Projects: no error found, on labels that also served to write the patterns. So not 1.0, but the lowest share that
    # would still give no error in 1 case out of 20.
    "project clear": 0.99,      # 216 of 216 links
    "project likely": 0.88,     # 24 of 24 links
    "bid": 0.93,                # no error in the 44 lots read by eye that pass every check; same rule
}


def _plain(row: dict) -> dict:
    """Values FalkorDB can hold; empty ones left out."""
    out = {}
    for k, v in row.items():
        if v is None or v == []:
            continue
        out[k] = float(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, (date, datetime)) else v
    return out


def read(conn) -> tuple[dict[str, list], dict[str, list]]:
    """Nodes and relations to write, from silver only."""
    def q(sql: str, *args) -> list[dict]:
        with conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(sql, args).fetchall()

    nodes: dict[str, list] = defaultdict(list)
    rels: dict[str, list] = defaultdict(list)
    facts: dict[str, dict] = {}                 # tender id -> source and dates shared by its relations
    tender_of: dict[tuple[str, str], str] = {}  # (kind, silver key) -> tender id in the graph

    def tender(row: dict, buyer: str, fact: dict) -> None:
        facts[row["id"]] = fact
        nodes["Tender"].append(row)
        rels["ISSUED"].append({"from": buyer, "to": row["id"], "extracted_by": "portal", "confidence": 1.0, **fact})

    def place(r: dict) -> dict:
        code = r["place_code"]
        return {"place_name": r["place_name"], "place_level": r["place_level"], "place_how": r["place_how"],
                "province_code": province.get(code, code) if code else None}

    def locate(tid: str, r: dict) -> None:
        level, fact = r["place_level"], {"from": tid, "extracted_by": "seed.match", **facts[tid]}
        if level in ON_THE_MAP:
            rels["LOCATED_IN"].append({**fact, "to": r["place_code"], "how": r["place_how"]})
        elif level == "province":
            rels["LOCATED_IN Province"].append({**fact, "to": r["place_code"], "how": r["place_how"]})
        elif level in REGION_ONLY:
            rels["LOCATED_IN Region"].append({**fact, "to": REGION, "how": r["place_how"] or REGION_ONLY[level]})

    with (SECTORS.parent / "communes.csv").open(encoding="utf-8") as f:
        province = {r["code"]: r["province_code"] for r in csv.DictReader(f)}

    # --- calls for bids, kept aside when their result is published: they become one tender ---
    opened = q("SELECT * FROM silver.open_notices ORDER BY notice_id")
    call_of = {o["tender_id"]: o for o in opened if o["tender_id"]}

    # --- bid openings: joined to their result, or else to their call for bids ---
    openings = q("""SELECT o.*, r.fetched_at FROM silver.openings o JOIN tender_openings_raw r
                    ON r.org_acronyme = split_part(o.opening_id, ':', 1) AND r.ref_consultation = split_part(o.opening_id, ':', 2) ORDER BY opening_id""")
    opening_of = {o["tender_id"] or o["notice_id"]: o for o in openings if o["tender_id"] or o["notice_id"]}

    def opening(o: dict | None) -> dict:
        return {"bid_lots_left_out": o["lots_left_out"]} if o else {}

    def call(o: dict) -> dict:
        return {"estimate_mad": o["estimate_mad"], "estimate_rule": o["estimate_rule"], "deadline": o["deadline"],
                "first_deadline": o["first_deadline"], "small_firms": o["small_firms"]}

    # --- results ---
    for t in q("""SELECT t.*, n.refs, n.source, n.first_seen, n.last_confirmed FROM silver.tenders t JOIN (
                      SELECT s.tender_id, array_agg(s.org_acronyme || ':' || s.ref_consultation ORDER BY s.published_at, 1) AS refs,
                             max(s.ref_consultation) FILTER (WHERE s.is_source) AS source,
                             min(r.fetched_at) AS first_seen, max(r.fetched_at) AS last_confirmed
                      FROM silver.tender_notices s JOIN tender_notices_raw r USING (org_acronyme, ref_consultation) GROUP BY 1) n
                  USING (tender_id) ORDER BY tender_id"""):
        tid, o, b = t["tender_id"], call_of.get(t["tender_id"]), opening_of.get(t["tender_id"])
        tender_of["award", tid] = tid
        fact = {"source": PORTAL.format(t["source"] or t["refs"][-1].split(":")[1], tid.split(":")[0]),
                "event_date": t["opening_date"] or t["last_published"], "published_at": t["last_published"],
                "first_seen": min(t["first_seen"], o["first_seen"]) if o else t["first_seen"], "last_confirmed": t["last_confirmed"]}
        tender({"id": tid, "stage": "result", "outcome": t["outcome"], "title": t["title"], "reference": t["reference"],
                "procedure": t["procedure"], "is_construction": t["is_construction"], "opening_date": t["opening_date"] or (b and b["opening_date"]),
                "published_at": t["last_published"], "first_published": t["first_published"],
                "portal_refs": t["refs"] + ([o["notice_id"]] if o else []) + ([b["opening_id"]] if b else []),
                **place(t), **(call(o) if o else {}), **opening(b)}, t["buyer_id"], fact)
        locate(tid, t)

    for o in opened:
        tid = o["tender_id"] or o["notice_id"]
        tender_of["open", o["notice_id"]] = tid
        if o["tender_id"]:
            continue
        org, ref = tid.split(":")
        b = opening_of.get(tid)
        fact = {"source": PORTAL.format(ref, org), "event_date": o["deadline"].date() if o["deadline"] else None,
                "published_at": o["published_at"], "first_seen": o["first_seen"], "last_confirmed": o["last_seen"]}
        tender({"id": tid, "stage": "opened" if b else o["status"], "title": o["title"], "reference": o["reference"], "procedure": o["procedure"],
                "published_at": o["published_at"], "opening_date": b and b["opening_date"],
                "portal_refs": [tid] + ([b["opening_id"]] if b else []), **place(o), **call(o), **opening(b)}, o["buyer_id"], fact)
        locate(tid, o)

    bid_fact = {}
    for o in openings:
        org, ref = o["opening_id"].split(":")
        bid_fact[o["opening_id"]] = {"source": PORTAL.format(ref, org), "event_date": o["opening_date"] or o["published_at"],
                                     "published_at": o["published_at"], "first_seen": o["fetched_at"], "last_confirmed": o["fetched_at"]}
        tid = tender_of["opening", o["opening_id"]] = o["tender_id"] or o["notice_id"] or o["opening_id"]
        if tid != o["opening_id"]:
            continue
        tender({"id": tid, "stage": "opened", "title": o["title"], "reference": o["reference"], "procedure": o["procedure"],
                "opening_date": o["opening_date"], "published_at": o["published_at"], "portal_refs": [tid], **place(o), **opening(o)},
               o["buyer_id"], bid_fact[tid])
        locate(tid, o)

    # --- planned contracts: works in the region, and any other line a notice is linked to ---
    for p in q("""SELECT p.*, l.published_at, l.first_seen, l.last_seen FROM silver.planned_contracts p JOIN silver.plans l USING (plan_key)
                  WHERE (p.issue IS NULL AND p.valid_to IS NULL AND p.category = 'travaux' AND p.place_level = ANY(%s))
                     OR p.planned_id IN (SELECT planned_id FROM silver.plan_links) ORDER BY p.planned_id""", list(IN_REGION)):
        tid = p["planned_id"]
        tender_of["planned", tid] = tid
        fact = {"source": f"plan {p['plan_key']}", "event_date": p["month_from"] or (str(p["year"]) if p["year"] else None),
                "published_at": p["published_at"], "first_seen": p["first_seen"], "last_confirmed": p["last_seen"]}
        tender({"id": tid, "stage": "planned", "title": p["object"], "project": p["project"], "category": p["category"],
                "budget_year": p["year"], "month_from": p["month_from"], "month_to": p["month_to"], "month_kind": p["month_kind"],
                "procedure": p["procedure"], "small_firms": p["small_firms"], "estimate_mad": p["estimate_mad"],
                "estimate_status": p["estimate_status"], "published_at": p["published_at"], "scanned": p["scanned"], "in_force": p["valid_to"] is None,
                **place(p)},
               p["buyer_id"], fact)
        locate(tid, p)

    issuers = {r["from"] for r in rels["ISSUED"]}
    nodes["Buyer"] = [{"id": b["buyer_id"], "name": b["name"], "org_acronyme": b["org_acronyme"], "commune_code": b["commune_code"]}
                      for b in q("SELECT * FROM silver.buyers ORDER BY buyer_id") if b["buyer_id"] in issuers]

    # --- lots, winners and bidders ---
    # The lots of an opening are matched to those of its result by position: only when both have as many.
    lots_of = {t: n for t, n in ((r["tender_id"], r["n"]) for r in q("SELECT tender_id, count(*) AS n FROM silver.lots GROUP BY 1"))}
    read_lots = q("""SELECT l.*, o.tender_id, o.lots_left_out + count(*) OVER (PARTITION BY opening_id) AS lots_read
                     FROM silver.opening_lots l JOIN silver.openings o USING (opening_id) ORDER BY opening_id, lot_no""")
    bid_lot = {(l["opening_id"], l["lot_no"]): f"{tender_of['opening', l['opening_id']]}#{l['lot_no']}" for l in read_lots
               if not l["tender_id"] or lots_of.get(l["tender_id"]) == l["lots_read"]}
    if len(bid_lot) < len(read_lots):
        print(f"Bids left out, the opening and its result have different lots: {len(read_lots) - len(bid_lot)} lots")
    opened_lot = {bid_lot[k]: {"bids_received": l["bids"], "estimate_mad": l["estimate_mad"], "reference_price_mad": l["reference_price_mad"]}
                  for l in read_lots if (k := (l["opening_id"], l["lot_no"])) in bid_lot}
    joint = {(w["tender_id"], w["lot_no"]): w["group_size"] for w in q("SELECT * FROM silver.lot_winners WHERE is_group")}
    lot_id = lambda r: f"{r['tender_id']}#{r['lot_no']}"  # noqa: E731
    for l in q("SELECT * FROM silver.lots ORDER BY tender_id, lot_no"):
        size = joint.get((l["tender_id"], l["lot_no"]))
        nodes["Lot"].append({"id": lot_id(l), "lot_no": l["lot_no"], "label": l["lot_label"], "outcome": l["outcome"],
                             "amount_mad": l["amount_mad"], "amount_min_mad": l["amount_min_mad"], "includes_tax": l["includes_tax"],
                             "amount_other_currency": l["amount_other_currency"], "amount_status": l["amount_status"],
                             "amount_rule": l["amount_rule"],
                             "joint_bid": bool(size), **opened_lot.get(lot_id(l), {})})
        rels["PART_OF"].append({"from": lot_id(l), "to": l["tender_id"], "extracted_by": PROMPT_VERSION, **facts[l["tender_id"]]})
    for w in q("SELECT * FROM silver.lot_winners ORDER BY tender_id, lot_no, member_no"):
        by_hand = w["winner_rule"] == "read_on_scan"
        rels["WON"].append({"from": w["company_id"], "to": lot_id(w), "winner_printed": w["winner_printed"], "joint_bid": w["is_group"],
                            "group_size": w["group_size"], "extracted_by": "seed/award_corrections.csv" if by_hand else PROMPT_VERSION,
                            "confidence": 1.0 if by_hand else CONFIDENCE["winner"], **facts[w["tender_id"]]})
    awarded = {lot["id"] for lot in nodes["Lot"] if lot["outcome"] == "awarded"}
    won = {(w["from"], w["to"]) for w in rels["WON"]}
    for l in read_lots:
        if not l["tender_id"]:                  # no result yet: the lot is known from the opening only
            lid = bid_lot[l["opening_id"], l["lot_no"]]
            nodes["Lot"].append({"id": lid, "lot_no": l["lot_no"], "label": l["lot_label"], "outcome": l["outcome"], **opened_lot[lid]})
            rels["PART_OF"].append({"from": lid, "to": lid.split("#")[0], "extracted_by": OPENING_VERSION, **bid_fact[l["opening_id"]]})
    for b in q("""SELECT b.*, c.company_id, l.includes_tax FROM silver.bids b JOIN silver.bid_companies c USING (opening_id, lot_no, bid_no)
                  JOIN silver.opening_lots l USING (opening_id, lot_no) ORDER BY opening_id, lot_no, bid_no, member_no"""):
        if lid := bid_lot.get((b["opening_id"], b["lot_no"])):
            rels["BID_ON"].append({"from": b["company_id"], "to": lid, "status": b["status"], "price_mad": b["price_mad"],
                                   "price_offered_mad": b["price_offered"], "includes_tax": b["includes_tax"], "bid_no": b["bid_no"],
                                   "joint_bid": b["is_group"], "group_size": b["group_size"], "bidder_printed": b["bidder"],
                                   "won": (b["company_id"], lid) in won if lid in awarded else None,
                                   "extracted_by": OPENING_VERSION, "confidence": CONFIDENCE["bid"], **bid_fact[b["opening_id"]]})
    seen: dict[str, list] = defaultdict(list)
    for r in rels["WON"] + rels["BID_ON"]:
        seen[r["from"]].append(r["first_seen"])
    nodes["Company"] = [{"tender_key": c["company_id"], "normalized_name": normalize_name(c["name"]), "name": c["name"],
                         "first_seen": min(seen[c["company_id"]]), "last_seen": max(seen[c["company_id"]])}
                        for c in q("SELECT * FROM silver.companies ORDER BY company_id") if c["company_id"] in seen]

    # --- types of works, and the plan each notice came from ---
    done = set()
    for w in q("SELECT * FROM silver.work_types ORDER BY kind, item_key, sector"):
        tid = tender_of.get((w["kind"], w["item_key"]))
        if tid and (tid, w["sector"]) not in done:
            done.add((tid, w["sector"]))
            rels["HAS_TYPE"].append({"from": tid, "to": w["sector"], "word": w["word"], "extracted_by": "silver.work_types",
                                     "confidence": CONFIDENCE["type"], **facts[tid]})
    for l in q("SELECT * FROM silver.plan_links JOIN silver.plan_checks USING (kind, notice_key) ORDER BY kind, notice_key, planned_id"):
        tid = tender_of[l["kind"], l["notice_key"]]
        if (tid, l["planned_id"]) not in done:
            done.add((tid, l["planned_id"]))
            rels["PLANNED_AS"].append({"from": tid, "to": l["planned_id"], "outcome": l["outcome"], "score": l["score"], "how": l["how"],
                                       "extracted_by": "silver.plan_match",
                                       "confidence": 1.0 if l["how"] == "read by hand" else CONFIDENCE[l["outcome"]], **facts[tid]})

    # --- major projects: seed nodes, and the tenders that belong to them ---
    for p in q("SELECT * FROM silver.projects ORDER BY project_id"):
        pid, code = p["project_id"], p["place_code"]
        nodes["Project"].append({"id": pid, "name": p["name"], "status": p["status"], "owner": p["owner"], "budget_mad": p["budget_mad"],
                                 "budget_confidence": p["confidence"] if p["budget_mad"] else None, "note": p["note"],
                                 "source": p["source"], "checked_on": p["checked_on"], "verified": True})
        fact = {"from": pid, "extracted_by": "seed/projects.csv", "source": p["source"], "last_confirmed": p["checked_on"]}
        rels["HAS_TYPE Project"].append({**fact, "to": p["sector"]})
        if p["part_of"]:
            rels["PART_OF Project"].append({**fact, "to": p["part_of"]})
        if code:
            rels["LOCATED_IN Project, Commune" if code in province else "LOCATED_IN Project, Province"].append({**fact, "to": code})
    for l in q("SELECT * FROM silver.project_links ORDER BY kind, item_key, project_id"):
        tid = tender_of.get((l["kind"], l["item_key"]))         # a planned contract outside the region is not in the graph
        if tid and (tid, l["project_id"]) not in done:
            done.add((tid, l["project_id"]))
            rels["BELONGS_TO"].append({"from": tid, "to": l["project_id"], "outcome": l["outcome"], "how": l["how"], "evidence": l["evidence"],
                                       "extracted_by": "silver.project_match",
                                       "confidence": 1.0 if l["how"] == "read by hand" else CONFIDENCE["project " + l["outcome"]], **facts[tid]})
    return nodes, rels


# relation -> (label, key) at each end; a word after the relation tells apart the same relation to another label
ENDS = {
    "ISSUED": (("Buyer", "id"), ("Tender", "id")), "LOCATED_IN": (("Tender", "id"), ("Commune", "id")),
    "LOCATED_IN Province": (("Tender", "id"), ("Province", "id")), "LOCATED_IN Region": (("Tender", "id"), ("Region", "id")),
    "PART_OF": (("Lot", "id"), ("Tender", "id")), "WON": (("Company", "tender_key"), ("Lot", "id")),
    "BID_ON": (("Company", "tender_key"), ("Lot", "id")),
    "HAS_TYPE": (("Tender", "id"), ("Sector", "id")), "PLANNED_AS": (("Tender", "id"), ("Tender", "id")),
    "BELONGS_TO": (("Tender", "id"), ("Project", "id")), "PART_OF Project": (("Project", "id"), ("Project", "id")),
    "LOCATED_IN Project, Commune": (("Project", "id"), ("Commune", "id")), "LOCATED_IN Project, Province": (("Project", "id"), ("Province", "id")),
    "HAS_TYPE Project": (("Project", "id"), ("Sector", "id")),
}


def _batches(rows: list):
    for i in range(0, len(rows), BATCH):
        yield rows[i:i + BATCH]


def check_input(graph, nodes: dict, rels: dict) -> None:
    """Stop before removing anything if a key is repeated or a relation would point nowhere."""
    places = {label: {r[0] for r in graph.query(f"MATCH (c:{label}) RETURN c.id").result_set} for label in ("Commune", "Province", "Region")}
    with SECTORS.open(encoding="utf-8") as f:
        ids = {**places, "Sector": {r["sector"] for r in csv.DictReader(f)}}
    for label, key in (("Tender", "id"), ("Lot", "id"), ("Buyer", "id"), ("Project", "id"), ("Company", "tender_key"), ("Company", "normalized_name")):
        found = [n[key] for n in nodes[label]]
        if len(found) != len(set(found)):
            raise SystemExit(f"{label}.{key} is not unique: {sorted({x for x in found if found.count(x) > 1})[:5]}")
        if key != "normalized_name":
            ids[label] = set(found)
    for name, ((a, _), (b, _)) in ENDS.items():
        lost = [r for r in rels[name] if r["from"] not in ids[a] or r["to"] not in ids[b]]
        if lost:
            raise SystemExit(f"{len(lost)} {name} relations have no node to point to, e.g. {lost[0]['from']} -> {lost[0]['to']}"
                             + (" (run seed.load first?)" if b in places else ""))


def _match_news_companies(graph, companies: list[dict]) -> int:
    """A company already named in the news keeps its node when exactly one has the same key (legal form and spaces aside)."""
    known = defaultdict(list)
    for (name,) in graph.query("MATCH (c:Company) RETURN c.normalized_name").result_set:
        known[company_key(name)].append(name)
    shared = 0
    for c in companies:
        if len(names := known.get(c["tender_key"], [])) == 1:
            c["normalized_name"], shared = names[0], shared + 1
    return shared


def load(graph, nodes: dict, rels: dict) -> None:
    check_input(graph, nodes, rels)
    ensure_unique_constraints(graph, [("Tender", "id"), ("Lot", "id"), ("Buyer", "id"), ("Project", "id"), ("Sector", "id"), ("Company", "normalized_name"),
                                      ("Company", "tender_key")])
    for label in OWN_NODES:                     # their relations go with them
        while graph.query(f"MATCH (n:{label}) WITH n LIMIT 5000 DELETE n RETURN count(n)").result_set[0][0]:
            pass
    graph.query("MATCH (c:Company) WHERE c.tender_key IS NOT NULL OPTIONAL MATCH (:Article)-[m:MENTIONS]->(c) "
                "WITH c, count(m) AS mentions WHERE mentions = 0 DELETE c")
    graph.query("MATCH (c:Company) WHERE c.tender_key IS NOT NULL SET c.tender_key = NULL")

    with SECTORS.open(encoding="utf-8") as f:
        graph.query("UNWIND $rows AS r MERGE (s:Sector {id: r.sector}) SET s.name = r.name, s.name_fr = r.name_fr, s.verified = true",
                    {"rows": list(csv.DictReader(f))})
    print(f"Companies also named in the news: {_match_news_companies(graph, nodes['Company'])}")
    for batch in _batches(nodes["Company"]):
        graph.query("""UNWIND $rows AS r MERGE (c:Company {normalized_name: r.normalized_name})
                       ON CREATE SET c.name = r.name, c.status = "candidate", c.first_seen = r.first_seen, c.last_seen = r.last_seen
                       SET c.tender_key = r.tender_key""", {"rows": [_plain(r) for r in batch]})
    for label in OWN_NODES:
        for batch in _batches(nodes[label]):
            graph.query(f"UNWIND $rows AS r CREATE (n:{label}) SET n = r", {"rows": [_plain(r) for r in batch]})
    for name, ((a, a_key), (b, b_key)) in ENDS.items():
        for batch in _batches(rels[name]):
            rows = [{"a": r["from"], "b": r["to"], "p": _plain({k: v for k, v in r.items() if k not in ("from", "to")})} for r in batch]
            graph.query(f"UNWIND $rows AS r MATCH (a:{a} {{{a_key}: r.a}}), (b:{b} {{{b_key}: r.b}}) CREATE (a)-[x:{name.split()[0]}]->(b) SET x = r.p",
                        {"rows": rows})


def check(graph, nodes: dict, rels: dict) -> bool:
    """Counts, and the awarded amount, in the graph against silver."""
    one = lambda query: graph.query(query).result_set[0][0]  # noqa: E731
    rows = [(f":{label}", len(nodes[label]), one(f"MATCH (n:{label}) RETURN count(n)")) for label in OWN_NODES]
    rows.append((":Company that bid or won", len(nodes["Company"]), one("MATCH (c:Company)-[:WON|BID_ON]->() RETURN count(DISTINCT c)")))
    for name, ((a, _), (b, _)) in ENDS.items():
        rows.append((name, len(rels[name]), one(f"MATCH (:{a})-[r:{name.split()[0]}]->(:{b}) RETURN count(r)")))
    rows.append(("awarded, MAD", round(sum(float(l["amount_mad"] or 0) for l in nodes["Lot"] if l["outcome"] == "awarded")),
                 round(one("MATCH (l:Lot {outcome: 'awarded'}) RETURN sum(l.amount_mad)"))))
    print(f"\n{'':30}{'silver':>16}{'graph':>16}")
    for what, want, got in rows:
        print(f"{what:30}{want:16,}{got:16,}{'' if want == got else '   DIFFERENT'}")
    return all(want == got for _, want, got in rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only compare the graph with silver")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with pg.connect() as conn:
        nodes, rels = read(conn)
    graph = get_graph()
    if not args.check:
        load(graph, nodes, rels)
    sys.exit(0 if check(graph, nodes, rels) else 1)
