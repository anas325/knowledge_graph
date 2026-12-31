"""
Graph search: find a name, look around a node, find how two nodes are linked, or run a read-only Cypher query.

Plain Python, no MCP here (agent_tools/server.py is the thin layer on top). Every function returns a Result whose text is what the
agent reads: short facts with their source, cut to a limit, and the date of the data. A GraphSearchError is a mistake the agent can fix.

An entity is written `Label:key` everywhere, for example `Company:gtr` or `Commune:6141010`.
"""

import csv
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from falkordb import Edge, Node, Path
from redis.exceptions import RedisError, ResponseError

from common.names import normalize_name
from db.db import get_graph
from seed.match import ALIASES as PLACE_ALIASES
from seed.match import place_key, skeleton
from silver.companies import company_key, load_aliases, resolve

KEYS = {"Company": "normalized_name", "Buyer": "id", "Tender": "id", "Lot": "id", "Commune": "id", "Province": "id", "Region": "id",
        "Sector": "id", "Project": "id", "Article": "url", "Person": "normalized_name", "Feed": "url", "Source": "domain"}
RELATIONS = {"ISSUED", "LOCATED_IN", "PART_OF", "WON", "BID_ON", "HAS_TYPE", "PLANNED_AS", "BELONGS_TO", "PUBLISHED", "MENTIONS", "MENTIONS_PERSON"}
PLACES = ("Commune", "Province", "Region")
STAGES = ("planned", "open", "closed", "withdrawn", "opened", "result")
KINDS = {"company": ("Company",), "buyer": ("Buyer",), "place": PLACES, "type": ("Sector",), "project": ("Project",),
         "tender": ("Tender",)}

TIMEOUT_MS = 10_000
SERVER_ROWS = 10_000        # FalkorDB stops here by itself (RESULTSET_SIZE)
MAX_TEXT = 300              # one value
MAX_RESULT = 20_000         # one answer
MAX_PATHS = 2_000
INDEX_SECONDS = 600
CLOSE = 0.82                # similarity below this is not proposed as a close spelling


class GraphSearchError(Exception):
    """The call cannot be answered as asked; the message says how to correct it."""


@dataclass
class Result:
    text: str
    rows: int               # rows shown
    total: int              # rows found, before any cut
    cut: bool = False       # rows or characters were left out


# --- running queries ------------------------------------------------------------------

def _run(query: str, params: dict | None = None, timeout: int = TIMEOUT_MS):
    """Always read-only: the database itself refuses a write."""
    return get_graph().ro_query(query, params, timeout=timeout)


def _rows(query: str, **params) -> list[list]:
    try:
        return _run(query, params).result_set
    except ResponseError as e:
        if "timed out" in str(e).lower():
            raise GraphSearchError("The search took too long and was stopped. Narrow it (stage, relation, fewer hops).") from e
        raise


# --- writing results ------------------------------------------------------------------

def _short(value, limit: int = MAX_TEXT) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit].rstrip() + f"... [cut, {len(text)} characters]"


def _mad(value) -> str:
    return f"{value:,.0f} MAD"


def _ref(label: str, key: str) -> str:
    return f"{label}:{key}"


def _node_ref(node: Node) -> str:
    label = (node.labels or ["?"])[0]
    return _ref(label, node.properties.get(KEYS.get(label, "id"), "?"))


def _value(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float):
        return f"{v:.0f}" if v.is_integer() else f"{v:.4g}" if abs(v) < 1 else f"{v:.2f}"
    if isinstance(v, Node):
        key = KEYS.get((v.labels or [""])[0])
        return f"({_node_ref(v)} {_value({k: x for k, x in v.properties.items() if k != key})})"
    if isinstance(v, Edge):
        return f"[{v.relation} {_value(v.properties)}]"
    if isinstance(v, Path):
        nodes, edges = v.nodes(), v.edges()
        out = _node_ref(nodes[0])
        for before, edge, node in zip(nodes, edges, nodes[1:]):
            forward = edge.src_node == before.id
            out += (f" -{edge.relation}-> " if forward else f" <-{edge.relation}- ") + _node_ref(node)
        return out
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {_value(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    return str(v)


def _answer(head: list[str], lines: list[str], total: int, notes: list[str] = (), more: str = "", skipped: int = 0) -> Result:
    """Head, then as many lines as fit, then what was left out, notes and the data date."""
    room = MAX_RESULT - sum(len(x) + 1 for x in (*head, *notes)) - 400
    shown = []
    for line in lines:
        if (room := room - len(line) - 1) < 0:
            break
        shown.append(line)
    cut = skipped + len(shown) < total
    foot = list(notes)
    if len(shown) < len(lines):
        foot.append(f"CUT: only {len(shown)} of {total} rows fit.")
    elif cut:
        foot.append(f"CUT: {len(shown)} of {total} rows shown.{' ' + more if more else ''}")
    foot.append(f"(tender data confirmed up to {_index().data_date}; today is {date.today()})")
    return Result("\n".join([*head, *shown, *foot]), len(shown), total, cut)


# --- names ----------------------------------------------------------------------------

@dataclass
class Entry:
    label: str
    key: str
    name: str
    about: str = ""
    names: set[str] = field(default_factory=set)    # normalized names it is known by
    keys: set[str] = field(default_factory=set)     # the same, reduced to what tells one entity from another


@dataclass
class Index:
    entries: list[Entry]
    built: float
    data_date: str


_cached: Index | None = None
_IN_PROJECT = "(t:Tender)-[:BELONGS_TO]->()-[:PART_OF*0..4]->(n)"      # the tenders of its parts too
_SMALL = {"de", "d", "du", "des", "la", "le", "les", "l", "et", "a", "au", "aux", "en"}


def _words(name: str) -> set[str]:
    return set(re.findall(r"\w+", normalize_name(name))) - _SMALL


def _squash(name: str) -> str:
    return re.sub(r"\W+", "", normalize_name(name))


def _place_keys(name: str) -> set[str]:
    return {place_key(name) or _squash(name)}       # place_key() is empty for Arabic


def _index() -> Index:
    """Every name in the graph, read again after INDEX_SECONDS."""
    global _cached
    if _cached and time.monotonic() - _cached.built < INDEX_SECONDS:
        return _cached
    entries: list[Entry] = []

    printed = defaultdict(set)      # names as printed on the notices, for wins without partners
    for key, name in _rows("MATCH (c:Company)-[w:WON|BID_ON]->() WHERE w.joint_bid = false "
                           "RETURN DISTINCT c.normalized_name, coalesce(w.winner_printed, w.bidder_printed)"):
        if name:
            printed[key].add(name)
    for key, name, tender_key, won, bids in _rows("MATCH (c:Company) OPTIONAL MATCH (c)-[:WON]->(l:Lot) WITH c, count(l) AS won "
                                                  "OPTIONAL MATCH (c)-[:BID_ON]->(b:Lot) "
                                                  "RETURN c.normalized_name, c.name, c.tender_key, won, count(DISTINCT b)"):
        known = {name or key, *printed[key]}
        entries.append(Entry("Company", key, name or key, f"{won} lots won" + (f", {bids} known bids" if bids else ""), {normalize_name(n) for n in known},
                             {company_key(n) for n in known} | ({tender_key} if tender_key else set())))
    for key, name, n in _rows("MATCH (b:Buyer) OPTIONAL MATCH (b)-[:ISSUED]->(t:Tender) RETURN b.id, b.name, count(t)"):
        entries.append(Entry("Buyer", key, name, f"{n} tenders", {normalize_name(name)}, {_squash(name)}))

    here = {(label, key): n for label, key, n in _rows(
        "MATCH (t:Tender)-[:LOCATED_IN]->()-[:PART_OF*0..4]->(p) RETURN labels(p)[0], p.id, count(DISTINCT t)")}
    with PLACE_ALIASES.open(encoding="utf-8") as f:
        districts = defaultdict(list)
        for r in csv.DictReader(f):
            if not r["place"].startswith("#"):
                districts[r["code"]].append(r["place"])
    for key, name, arabic, kind, province in _rows("MATCH (c:Commune) RETURN c.id, c.name, c.name_ar, c.kind, c.province"):
        known = [name, *districts[key], *([arabic, arabic.partition(" ")[2]] if arabic else [])]     # with and without "commune"
        entries.append(Entry("Commune", key, name, f"{kind.replace('_', ' ')} in {province}, {here.get(('Commune', key), 0)} tenders",
                             {normalize_name(n) for n in known} - {""}, set().union(*map(_place_keys, known)) - {""}))
    for label in ("Province", "Region"):
        for key, name in _rows(f"MATCH (p:{label}) RETURN p.id, p.name"):
            entries.append(Entry(label, key, name, f"{label.lower()}, {here.get((label, key), 0)} tenders", {normalize_name(name)},
                                 _place_keys(name)))
    for key, name, french, n in _rows("MATCH (s:Sector) OPTIONAL MATCH (s)<-[:HAS_TYPE]-(t:Tender) RETURN s.id, s.name, s.name_fr, count(t)"):
        known = {key, name, french or name}
        entries.append(Entry("Sector", key, name, f"type of works, {n} tenders", {normalize_name(k) for k in known},
                             {_squash(k) for k in known}))
    for key, name, status, n in _rows(f"MATCH (p:Project) OPTIONAL MATCH {_IN_PROJECT.replace('(n)', '(p)')} "
                                      "RETURN p.id, p.name, p.status, count(DISTINCT t)"):
        known = {name, key.replace("-", " ")}
        entries.append(Entry("Project", key, name, f"major project, status {status.replace('_', ' ')}, {n} tenders",
                             {normalize_name(k) for k in known}, {_squash(k) for k in known}))
    for key, title, reference, stage, place, refs in _rows(
            "MATCH (t:Tender) RETURN t.id, t.title, t.reference, t.stage, t.place_name, t.portal_refs"):
        ids = [key, *(refs or []), *(r.split(":")[-1] for r in refs or []), *([reference] if reference else [])]
        entries.append(Entry("Tender", key, title or "(no title)", f"{stage}, {place or 'no place'}", {normalize_name(title or "")},
                             {_squash(i) for i in ids}))
    latest = _rows("MATCH ()-[r:ISSUED]->() RETURN max(r.last_confirmed)")[0][0]
    _cached = Index(entries, time.monotonic(), (latest or "unknown")[:10])
    return _cached


def _score(e: Entry, name: str, words: set[str], keys: dict[str, set[str]], aliases: set[str]) -> tuple[float, str]:
    if name in e.names:
        return 1.0, "exact name"
    wanted = keys["Place" if e.label in PLACES else e.label if e.label in keys else "Other"]
    if e.label == "Company" and e.keys & aliases:
        return 0.97, "approved alias"
    if wanted & e.keys:
        return 0.98, "same name, spelling aside"
    best = (0.0, "")
    for known in e.names:
        have = _words(known)
        if words and words <= have:
            best = max(best, (0.8 + 0.1 * len(words) / len(have), "contains every word"))
        elif have and len(have) > 1 and have <= words:
            best = max(best, (0.78, "its whole name is in yours"))
    if best[0] or e.label == "Tender":
        return best
    for a in wanted:
        for b in e.keys:
            if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 4:
                continue
            m = SequenceMatcher(None, a, b)
            if m.real_quick_ratio() >= CLOSE and m.quick_ratio() >= CLOSE and (r := m.ratio()) >= CLOSE:
                best = max(best, (0.75 * r, "CLOSE SPELLING ONLY, check it"))
            elif e.label in PLACES and len(skeleton(a)) >= 3 and skeleton(a) == skeleton(b):
                best = max(best, (0.6, "CLOSE SPELLING ONLY, check it"))
    return best


def find_entity(name: str, kind: str | None = None, limit: int = 10) -> Result:
    """Graph nodes with this name. Never picks one silently: every candidate comes with how it matched."""
    if not (wanted := normalize_name(name)):
        raise GraphSearchError("Give a name to look for.")
    if kind is not None and kind not in KINDS:
        raise GraphSearchError(f"kind must be one of {', '.join(KINDS)}.")
    labels = KINDS[kind] if kind else tuple(x for k, v in KINDS.items() if k != "tender" for x in v)
    keys = {"Company": {company_key(name)}, "Place": _place_keys(name), "Other": {_squash(name)}}
    alias = resolve(company_key(name), load_aliases()[0])
    aliases = {alias} if alias != company_key(name) else set()
    words = _words(name)
    found = [(*s, e) for e in _index().entries if e.label in labels and (s := _score(e, wanted, words, keys, aliases))[0]]
    found.sort(key=lambda x: (-x[0], x[2].label, x[2].name))
    if not found:
        other = "" if kind == "tender" else ' Titles of tenders are searched only with kind="tender".'
        return _answer([f'Nothing named "{_short(name, 100)}" in the graph.{other} It covers public works in Casablanca-Settat, '
                        "so a missing name does not prove it does not exist."], [], 0)
    lines = [f"{_ref(e.label, e.key)} | {_short(e.name)} | {e.about} | {how}" for _, how, e in found[:limit]]
    best = [e for s, _, e in found if s >= 0.97]
    notes = []
    if len(best) > 1:
        notes.append(f"NOTE: {len(best)} nodes fit equally well. Choose by kind and province, or ask the user; do not assume.")
    elif not best:
        notes.append("NOTE: no node has exactly this name. Say so if you use one of these.")
    return _answer([f'{len(found)} match "{_short(name, 100)}" (ref | name | about | how it matched):'], lines, len(found), notes,
                   "Give a longer name, a kind or a higher limit.")


# --- one node and its neighbours ------------------------------------------------------

def _parse(ref: str) -> tuple[str, str]:
    label, _, key = ref.strip().partition(":")
    if label not in KEYS or not key:
        raise GraphSearchError(f'"{_short(ref, 80)}" is not a reference. Write Label:key, such as Company:gtr, as given by find_entity.')
    return label, key


def _get(ref: str) -> tuple[str, str, Node]:
    label, key = _parse(ref)
    rows = _rows(f"MATCH (n:{label} {{{KEYS[label]}: $key}}) RETURN n", key=key)
    if not rows:
        raise GraphSearchError(f'No {label} has the key "{_short(key, 80)}". Look it up with find_entity.')
    return label, key, rows[0][0]


_BELOW = "(t:Tender)-[:LOCATED_IN]->()-[:PART_OF*0..4]->(n)"
# For each label: relation as the agent asks for it -> (what it is, pattern from n, the variable that is the neighbour, its label)
VIEWS: dict[str, dict[str, tuple[str, str, str, str]]] = {
    "Company": {"wins": ("lots it won", "(n)-[:WON]->(l:Lot)", "l", "Lot"),
                "partners": ("companies it won a lot with, jointly", "(n)-[:WON]->(:Lot)<-[:WON]-(c:Company)", "c", "Company"),
                "bids": ("lots it bid on, in the bid openings collected so far", "(n)-[:BID_ON]->(l:Lot)", "l", "Lot"),
                "rivals": ("companies that bid against it", "(n)-[x:BID_ON]->(:Lot)<-[y:BID_ON]-(c:Company)", "c", "Company"),
                "articles": ("news naming it", "(n)<-[:MENTIONS]-(a:Article)", "a", "Article")},
    "Buyer": {"tenders": ("tenders it plans or published", "(n)-[:ISSUED]->(t:Tender)", "t", "Tender")},
    "Sector": {"tenders": ("tenders of this type", "(n)<-[:HAS_TYPE]-(t:Tender)", "t", "Tender")},
    "Tender": {"lots": ("its lots, with winners", "(n)<-[:PART_OF]-(l:Lot)", "l", "Lot"),
               "buyer": ("who issued it", "(n)<-[:ISSUED]-(b:Buyer)", "b", "Buyer"),
               "place": ("where", "(n)-[:LOCATED_IN]->(p)", "p", ""),
               "types": ("types of works", "(n)-[:HAS_TYPE]->(s:Sector)", "s", "Sector"),
               "projects": ("major projects it belongs to", "(n)-[:BELONGS_TO]->(p:Project)", "p", "Project"),
               "plan": ("planned contract it came from", "(n)-[:PLANNED_AS]->(t:Tender)", "t", "Tender"),
               "notices": ("notices that came from this planned contract", "(n)<-[:PLANNED_AS]-(t:Tender)", "t", "Tender")},
    "Project": {"tenders": ("tenders of the project, its parts included", _IN_PROJECT, "t", "Tender"),
                "parts": ("projects inside it", "(n)<-[:PART_OF]-(p:Project)", "p", "Project"),
                "part_of": ("the project it is part of", "(n)-[:PART_OF]->(p:Project)", "p", "Project"),
                "place": ("where; none = several places", "(n)-[:LOCATED_IN]->(p)", "p", ""),
                "types": ("type of works", "(n)-[:HAS_TYPE]->(s:Sector)", "s", "Sector")},
    "Lot": {"winners": ("who won it", "(n)<-[:WON]-(c:Company)", "c", "Company"),
            "bidders": ("companies that bid on it, when known", "(n)<-[:BID_ON]-(c:Company)", "c", "Company"),
            "tender": ("the tender it belongs to", "(n)-[:PART_OF]->(t:Tender)", "t", "Tender")},
    "Article": {"companies": ("companies it names", "(n)-[:MENTIONS]->(c:Company)", "c", "Company"),
                "people": ("people in public roles it names", "(n)-[:MENTIONS_PERSON]->(p:Person)", "p", "Person")},
    "Person": {"articles": ("news naming them", "(n)<-[:MENTIONS_PERSON]-(a:Article)", "a", "Article")},
    "Feed": {"articles": ("its articles", "(n)-[:PUBLISHED]->(a:Article)", "a", "Article")},
    "Source": {"articles": ("its articles", "(n)-[:PUBLISHED]->(a:Article)", "a", "Article")},
}
for _label in PLACES:
    VIEWS[_label] = {"tenders": ("tenders here, places inside it included", _BELOW, "t", "Tender"),
                     "part_of": ("the place it belongs to", "(n)-[:PART_OF]->(p)", "p", ""),
                     "inside": ("places directly inside it", "(n)<-[:PART_OF]-(p)", "p", ""),
                     "projects": ("major projects here, places inside it included", "(m:Project)-[:LOCATED_IN]->()-[:PART_OF*0..4]->(n)",
                                  "m", "Project")}

# Newest first. Empty dates last: FalkorDB puts them first when sorting downwards.
_TENDER_ORDER = "coalesce(x.opening_date, x.deadline, x.month_from, toString(x.budget_year), x.published_at, '') DESC, x.id"


def _tender_lines(ids: list[str]) -> list[str]:
    details = {}
    for t, buyer, buyer_id, source, planned_id, noticed, lots in _rows(
            """MATCH (t:Tender) WHERE t.id IN $ids OPTIONAL MATCH (b:Buyer)-[i:ISSUED]->(t) WITH t, b, i
               OPTIONAL MATCH (t)-[:PLANNED_AS]->(p:Tender) WITH t, b, i, collect(p.id) AS plans
               OPTIONAL MATCH (t)<-[:PLANNED_AS]-(x:Tender) WITH t, b, i, plans, collect(x.id) AS notices
               OPTIONAL MATCH (t)<-[:PART_OF]-(l:Lot) OPTIONAL MATCH (l)<-[:WON]-(c:Company)
               WITH t, b, i, plans, notices, l, collect(c.name) AS winners
               RETURN t, b.name, b.id, i.source, plans, notices, collect([l.outcome, l.amount_mad, l.amount_status, winners])""", ids=ids):
        p = t.properties
        parts = [_ref("Tender", p["id"]), p["stage"] + (f", {p['outcome']}" if p.get("outcome") else "")]
        if p["stage"] == "planned":
            months = " to ".join(dict.fromkeys(m[:7] for m in (p.get("month_from"), p.get("month_to")) if m))
            parts.append(f"planned for {months or p.get('budget_year') or 'no date'}")
            if noticed:
                parts.append("ALREADY PUBLISHED as " + ", ".join(_ref("Tender", n) for n in noticed[:3]))
            if not p.get("in_force", True):
                parts.append("dropped from the newer plan")
        elif p["stage"] == "result":
            parts.append(f"bids opened {p.get('opening_date') or '?'}, published {p.get('published_at') or '?'}")
        elif p["stage"] == "opened":
            parts.append(f"bids opened {p.get('opening_date') or '?'}, no result in our data")
        else:
            deadline = (p.get("deadline") or "")[:10]
            parts.append(f"deadline {deadline or 'unknown'}" + (" (passed)" if deadline and deadline < str(date.today()) else ""))
        parts.append(f'"{_short(p.get("title") or "no title", 160)}"')
        parts.append(f"at {p.get('place_name') or 'no place named'}")
        awarded = [x for x in lots if x[0] == "awarded"]
        if awarded:
            known = [x[1] for x in awarded if x[1] is not None]
            missing, single = len(awarded) - len(known), sum(x[2] == "single_reading" for x in awarded)
            parts.append((_mad(sum(known)) if known else "amount missing") + f" over {len(awarded)} awarded lot(s)"
                         + (f", {missing} without amount" if missing and known else "") + (f", {single} read only once" if single else ""))
            names = list(dict.fromkeys(w for x in awarded for w in x[3]))
            parts.append("won by " + ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else ""))
        elif chosen := [x for x in lots if x[0] == "chosen"]:
            parts.append(f"{len(chosen)} lot(s) with a PROVISIONAL winner, see relation=\"lots\"")
        elif p.get("estimate_mad"):
            parts.append(f"estimate {_mad(p['estimate_mad'])}")
        parts += [f"buyer {_short(buyer, 100)}", f"source {source}"]
        details[p["id"]] = " | ".join(parts)
    return [details[i] for i in ids if i in details]


def _bids(ids: list[str]) -> dict[str, list[dict]]:
    """The bids on each lot, cheapest first; a joint bid is one bid."""
    found: dict[str, dict] = defaultdict(dict)
    for lot, no, name, key, status, price, tax, source in _rows(
            """MATCH (l:Lot)<-[x:BID_ON]-(c:Company) WHERE l.id IN $ids
               RETURN l.id, x.bid_no, c.name, c.normalized_name, x.status, x.price_mad, x.includes_tax, x.source ORDER BY x.bid_no, c.name""", ids=ids):
        bid = found[lot].setdefault(no, {"names": [], "keys": set(), "status": status, "price": price, "tax": tax, "source": source})
        bid["names"].append(name)
        bid["keys"].add(key)
    return {lot: sorted(bids.values(), key=lambda b: (b["price"] is None, b["price"] or 0)) for lot, bids in found.items()}


_STATUS = {"chosen": "chosen, provisional", "not_chosen": "not chosen", "eliminated": "eliminated"}


def _bid(b: dict) -> str:
    tax = {True: "", False: " without tax"}.get(b["tax"], ", tax not stated")
    return (_mad(b["price"]) + tax if b["price"] is not None else "no price") + f" ({_STATUS.get(b['status'], b['status'])})"


def _lot_lines(ids: list[str], bidder: str | None = None) -> list[str]:
    """`bidder`: show this company's own bid first."""
    details, bids = {}, _bids(ids)
    for l, winners, confidence, t, buyer, source in _rows(
            """MATCH (l:Lot)-[r:PART_OF]->(t:Tender) WHERE l.id IN $ids OPTIONAL MATCH (b:Buyer)-[:ISSUED]->(t) WITH l, r, t, b
               OPTIONAL MATCH (l)<-[w:WON]-(c:Company)
               RETURN l, collect([c.name, c.normalized_name]), min(w.confidence), t, b.name, r.source""", ids=ids):
        p, tp = l.properties, t.properties
        winners = [w for w in winners if w[1]]
        amount = _mad(p["amount_mad"]) if p.get("amount_mad") is not None else "no amount"
        parts = [_ref("Lot", p["id"]), p.get("outcome") or "?",
                 "no result in our data" if tp.get("stage") == "opened" else
                 f"{amount} ({p.get('amount_status') or 'no status'}{', joint bid, amount for all winners together' if p.get('joint_bid') else ''})"]
        received = bids.get(p["id"], [])
        if own := [b for b in received if bidder in b["keys"]]:
            parts.insert(1, "its bid: " + ", ".join(map(_bid, own)))
        if p.get("amount_min_mad") is not None:
            parts.append(f"minimum {_mad(p['amount_min_mad'])}")
        if winners:
            parts.append("won by " + ", ".join(f"{n} ({_ref('Company', k)})" for n, k in winners)
                         + (f", confidence {confidence}" if confidence else ""))
        if p.get("bids_received") is not None:
            shown = "; ".join(f"{' + '.join(b['names'])} {_bid(b)}" for b in received[:8])
            parts.append(f"{p['bids_received']} bid(s) received" + (f": {shown}" if shown else "")
                         + (f" and {len(received) - 8} more" if len(received) > 8 else "")
                         + (f" [bids from {received[0]['source']}]" if received and received[0]["source"] != source else ""))
        parts += [f'"{_short(tp.get("title") or "no title", 160)}"', f"at {tp.get('place_name') or 'no place named'}",
                  f"bids opened {tp.get('opening_date') or '?'}", f"buyer {_short(buyer, 100)}", f"source {source}"]
        details[p["id"]] = " | ".join(parts)
    return [details[i] for i in ids if i in details]


def _from(label: str, pattern: str) -> str:
    # The WITH is needed: without it FalkorDB finds nothing when a path of variable length ends at a node matched just before.
    # The WHERE too: FalkorDB may walk the same relation there and back, making a company its own partner.
    itself = " WHERE c <> n" if "(c:Company)" in pattern and pattern.startswith("(n)-[:WON]") else ""
    if "[y:BID_ON]" in pattern:         # partners of a joint bid share its number: not rivals
        itself = " WHERE c <> n AND x.bid_no <> y.bid_no"
    return f"MATCH (n:{label} {{{KEYS[label]}: $key}}) WITH n MATCH {pattern}{itself}"


def _count(label: str, view: tuple, key: str, stage: str | None) -> tuple[int, dict[str, int]]:
    _, pattern, var, target = view
    match = _from(label, pattern)
    if target == "Tender":
        by = {s: n for s, n in _rows(f"{match} RETURN {var}.stage, count(DISTINCT {var})", key=key) if not stage or s == stage}
        return sum(by.values()), by
    return _rows(f"{match} RETURN count(DISTINCT {var})", key=key)[0][0], {}


def _neighbours(label: str, view: tuple, key: str, stage: str | None, limit: int, offset: int) -> list[str]:
    _, pattern, var, target = view
    match = _from(label, pattern)
    page = "SKIP $offset LIMIT $limit"
    args = {"key": key, "offset": offset, "limit": limit}
    if target == "Tender":
        where = "WHERE x.stage = $stage" if stage else ""
        ids = _rows(f"{match} WITH DISTINCT {var} AS x {where} RETURN x.id ORDER BY {_TENDER_ORDER} {page}", stage=stage, **args)
        return _tender_lines([i for i, in ids])
    if target == "Lot":
        ids = _rows(f"{match} WITH DISTINCT {var} AS y MATCH (y)-[:PART_OF]->(x:Tender) RETURN y.id ORDER BY {_TENDER_ORDER}, y.lot_no {page}",
                    **args)
        return _lot_lines([i for i, in ids], key if label == "Company" and view is VIEWS["Company"]["bids"] else None)
    if target == "Article":
        rows = _rows(f"{match} WITH DISTINCT {var} AS x RETURN x.title, x.url, x.published_at ORDER BY coalesce(x.published_at, '') DESC {page}",
                     **args)
        return [f'"{_short(t or "no title", 160)}" | {(d or "no date")[:10]} | source {u}' for t, u, d in rows]
    rows = _rows(f"{match} WITH {var} AS x, count(*) AS times RETURN x, times ORDER BY times DESC, x.name {page}", **args)
    many = " | {} times" if view in (VIEWS["Company"]["partners"], VIEWS["Company"]["rivals"]) else ""
    return [f"{_node_ref(x)} | {_short(x.properties.get('name') or '')}"
            + (f" | {x.properties['kind'].replace('_', ' ')}" if x.properties.get("kind") else "") + many.format(n) for x, n in rows]


def _company_sum(key: str) -> str | None:
    lots, known, total, joint, first, last = _rows(
        """MATCH (:Company {normalized_name: $key})-[:WON]->(l:Lot)-[:PART_OF]->(t:Tender) WITH DISTINCT l, t
           RETURN count(l), count(l.amount_mad), sum(l.amount_mad), toInteger(sum(CASE WHEN l.joint_bid THEN 1 ELSE 0 END)),
                  min(t.opening_date), max(t.opening_date)""", key=key)[0]
    if not lots:
        return None
    return (f"Won {lots} lots, bids opened {first} to {last}: {_mad(total)} over the {known} with an amount"
            + (f". {joint} were joint bids, counted here in full although shared" if joint else ""))


def _bid_sum(key: str) -> str | None:
    lots, chosen, eliminated, first, last = _rows(
        """MATCH (:Company {normalized_name: $key})-[x:BID_ON]->(l:Lot) RETURN count(DISTINCT l),
           toInteger(sum(CASE WHEN x.status = "chosen" THEN 1 ELSE 0 END)), toInteger(sum(CASE WHEN x.status = "eliminated" THEN 1 ELSE 0 END)),
           min(x.event_date), max(x.event_date)""", key=key)[0]
    if not lots:
        return None
    return (f"Bid on {lots} lots in the bid openings collected so far, {first} to {last}: chosen (provisionally) {chosen} times, eliminated {eliminated}. "
            "Only a sample of openings is collected: never compute its success rate from wins and bids together")


def _project_sum(key: str, budget: float | None) -> str:
    tenders, lots, known, total, single = _rows(
        f"""{_from("Project", _IN_PROJECT)} WITH DISTINCT t WHERE t.stage = "result" OPTIONAL MATCH (t)<-[:PART_OF]-(l:Lot {{outcome: "awarded"}})
            RETURN count(DISTINCT t), count(l), count(l.amount_mad), sum(l.amount_mad),
                   toInteger(sum(CASE WHEN l.amount_status = "single_reading" THEN 1 ELSE 0 END))""", key=key)[0]
    text = (f"Awarded: {_mad(total or 0)} over the {known} awarded lots with an amount, of {lots}, in {tenders} results (each counted once, "
            f"parts included; {single} read only once).") if tenders else "No result yet in the collected tenders."
    if budget:
        text += f" budget_mad ({_mad(budget)}) is a figure from the press or the owner: never add it to awards or to another project's budget."
    return text + " Only tenders of the public portal: other contracts of the project may exist."


def explore(ref: str, relation: str | None = None, stage: str | None = None, limit: int = 20, offset: int = 0) -> Result:
    """Without `relation`: the node's facts and what it is linked to. With it: the neighbours, page by page."""
    if stage is not None and stage not in STAGES:
        raise GraphSearchError(f"stage must be one of {', '.join(STAGES)}.")
    label, key, node = _get(ref)
    views = VIEWS[label]
    if relation is not None and relation not in views:
        raise GraphSearchError(f"A {label} has these relations: {', '.join(views)}.")
    if stage and not any(v[3] == "Tender" for r, v in views.items() if relation in (None, r)):
        raise GraphSearchError(f"stage only filters tenders, and {'this relation' if relation else 'a ' + label} does not list any."
                               + (""))
    title = f"{_ref(label, key)} | {_short(node.properties.get('name') or node.properties.get('title') or '')}"

    if relation:
        total, by_stage = _count(label, views[relation], key, stage)
        lines = _neighbours(label, views[relation], key, stage, limit, offset)
        split = f" ({', '.join(f'{n} {s}' for s, n in by_stage.items())})" if by_stage else ""
        first = f", from number {offset + 1}" if offset else ""
        return _answer([title, f"{relation}: {total} {views[relation][0]}{split}{first}"], lines, total,
                         more=f"Next page: offset={offset + len(lines)}." if lines else "Nothing at this offset.", skipped=offset)

    if label == "Tender":
        head = [*_tender_lines([key])]
    elif label == "Lot":
        head = [*_lot_lines([key])]
    else:
        head = [title]
    skip = {KEYS[label], "name", "title"}
    head.append("Facts: " + _short("; ".join(f"{k} = {_value(v)}" for k, v in sorted(node.properties.items()) if k not in skip), 1500))
    if label == "Company" and (won := _company_sum(key)):
        head.append(won)
    if label == "Company" and (bids := _bid_sum(key)):
        head.append(bids)
    if label == "Project":
        head.append(_project_sum(key, node.properties.get("budget_mad")))
    lines = []
    for name, view in views.items():
        total, by_stage = _count(label, view, key, stage)
        if not total:
            lines.append(f"{name}: none ({view[0]})")
            continue
        split = f" ({', '.join(f'{n} {s}' for s, n in by_stage.items())})" if by_stage else ""
        lines.append(f"{name}: {total} {view[0]}{split}" + (", the first 3:" if total > 3 else ":"))
        lines += ["  " + x for x in _neighbours(label, view, key, stage, 3, 0)]
    return _answer(head, lines, len(lines), [f'To list a relation in full: explore("{_ref(label, key)}", relation="...").'])


# --- how two nodes are linked ---------------------------------------------------------

_PATH_RELATIONS = ["WON", "BID_ON", "PART_OF", "ISSUED", "PLANNED_AS", "BELONGS_TO", "MENTIONS"]
_THROUGH = {"places": "LOCATED_IN", "types": "HAS_TYPE"}
_PLAIN = ("Lot", "Tender")      # steps on the way; what matters is the buyer, company or place in between


def find_connections(a: str, b: str, through: list[str] | None = None, max_hops: int = 6, limit: int = 10) -> Result:
    """The shortest paths between two nodes, grouped by the entities they pass through."""
    if unknown := set(through or []) - set(_THROUGH):
        raise GraphSearchError(f"through takes {' and '.join(_THROUGH)}, not {', '.join(sorted(unknown))}.")
    (la, ka, na), (lb, kb, nb) = _get(a), _get(b)
    if (la, ka) == (lb, kb):
        raise GraphSearchError("Both ends are the same node.")
    use = set(through or [])
    use |= {"places"} if {la, lb} & set(PLACES) else set()
    use |= {"types"} if "Sector" in (la, lb) else set()
    relations = _PATH_RELATIONS + [_THROUGH[t] for t in sorted(use)]
    rows = _rows(f"""MATCH (a:{la} {{{KEYS[la]}: $a}}), (b:{lb} {{{KEYS[lb]}: $b}}) WITH a, b
                     MATCH p = allShortestPaths((a)-[:{'|'.join(relations)}*..{int(max_hops)}]-(b))
                     RETURN [n IN nodes(p) | [labels(n)[0], coalesce(n.normalized_name, n.id, n.url), coalesce(n.name, n.title, n.id)]],
                            [r IN relationships(p) | type(r)], [r IN relationships(p) | r.source], [r IN relationships(p) | [r.won, r.bid_no]] LIMIT {MAX_PATHS}""", a=ka, b=kb)
    names = f"{_ref(la, ka)} ({_short(na.properties.get('name') or '', 80)}) and {_ref(lb, kb)} ({_short(nb.properties.get('name') or '', 80)})"
    left_out = [t for t in _THROUGH if t not in use]
    if not rows:
        hint = f" Shared {' or '.join(left_out)} were not looked at: try through={left_out}." if left_out else ""
        return _answer([f"No link of at most {max_hops} steps between {names}.{hint}"], [], 0)

    groups: dict[tuple, list] = defaultdict(list)
    for nodes, kinds, sources, bids in rows:
        if any(k == "BID_ON" and b[0] for k, b in zip(kinds, bids)):
            continue                    # the winner's own bid: the same path is there through WON
        for i, node in enumerate(nodes[1:-1]):
            if node[0] == "Lot" and kinds[i] == kinds[i + 1] == "BID_ON":
                kinds[i] = "BID_ON (same joint bid)" if bids[i][1] == bids[i + 1][1] else "BID_ON (against each other)"
        via = tuple(n[1] if n[0] not in _PLAIN else "" for n in nodes[1:-1])
        groups[tuple(n[0] for n in nodes), tuple(kinds), via].append((nodes, sources))
    lines = []
    ranked = sorted(groups.items(), key=lambda x: -len(x[1]))
    for (labels, kinds, via), paths in ranked[:limit]:
        steps = [_ref(la, ka)]
        for i, kind in enumerate(kinds, 1):
            if i == len(labels) - 1:
                step = _ref(lb, kb)
            elif via[i - 1]:
                name = paths[0][0][i][2]
                step = f"{_ref(labels[i], via[i - 1])} ({_short(name, 80)})"
            else:
                n = len({p[0][i][1] for p in paths})
                step = f"{n} {labels[i].lower()}{'s' if n > 1 else ''}"
            steps.append(f"-{kind}- {step}")
        lines.append("* " + " ".join(steps))
        nodes, sources = paths[0]
        example = [f'{_ref(n[0], n[1])}' + (f' "{_short(n[2], 120)}"' if n[0] in ("Tender", "Article") else "") for n in nodes[1:-1]]
        cited = [s for s in dict.fromkeys(sources) if s]
        lines.append(f"  example: {' ; '.join(example) or 'linked directly'}" + (f" | source {' ; '.join(cited)}" if cited else ""))
    notes = [f"These are only the shortest links ({len(kinds)} steps); longer ones may exist."]
    if len(rows) == MAX_PATHS:
        notes.append(f"More than {MAX_PATHS} paths: counts are at least these.")
    if left_out:
        notes.append(f"Shared {' and '.join(left_out)} were left out, as nearly everything meets there.")
    if {la, lb} & set(PLACES):
        notes.append("Tenders in places inside this one are longer links: list them with explore(relation=\"tenders\").")
    result = _answer([f"{len(groups)} kind(s) of link between {names}:"], lines, 2 * len(groups), notes)
    result.rows, result.total = min(limit, result.rows // 2), len(groups)
    return result


# --- free queries ---------------------------------------------------------------------

_PROCEDURES = ("db.labels", "db.relationshipTypes", "db.propertyKeys", "algo.SPpaths", "algo.SSpaths", "algo.BFS", "algo.pageRank", "algo.WCC")
_COMMENT = r"/\*.*?(?:\*/|\Z)|//[^\n]*"
_TEXT = r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`[^`]*`"


def _bare(query: str) -> str:
    """The query without its strings and comments."""
    return re.sub(f"{_TEXT}|{_COMMENT}", lambda m: " " if m.group().startswith("/") else " ? ", query, flags=re.S)


def check_query(query: str, params: dict | None = None) -> None:
    """Refuse what read-only mode would let through: reading a file or a URL, and procedures not on the list."""
    # Looked for in the text as written too, strings included, so odd quoting cannot hide it.
    for text in (query, re.sub(_COMMENT, " ", query, flags=re.S), _bare(query)):
        if re.search(r"\bload\s+csv\b", text, re.I):
            raise GraphSearchError("LOAD CSV is not allowed: this tool only reads the graph.")
    for m in re.finditer(r"\bcall\b\s*([\w.]*)\s*(\{)?", _bare(query), re.I):
        if m.group(1).lower() not in {p.lower() for p in _PROCEDURES} and not (m.group(2) and not m.group(1)):
            raise GraphSearchError(f"CALL {m.group(1) or '...'} is not allowed. Allowed: {', '.join(_PROCEDURES)}.")
    for name in params or {}:
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise GraphSearchError(f'"{_short(name, 40)}" is not a parameter name: use letters, digits and _.')


def _with_between(query: str) -> str | None:
    """The query with `WITH *` before every MATCH that follows another, or None when it cannot need it.

    FalkorDB silently finds nothing when a path of variable length ends at a node matched in the MATCH just before (see _from).
    `WITH *` keeps every variable, so the meaning stays the same."""
    bare = re.sub(f"{_TEXT}|{_COMMENT}", lambda m: " " * len(m.group()), query, flags=re.S)      # same positions as the query
    if not re.search(r"\[[^\]]*\*", bare) or re.search(r"\b(?:call|union)\b", bare, re.I):
        return None
    spots = [m.start() for m in re.finditer(r"\b(?:optional\s+)?match\b", bare, re.I)][1:]
    for at in reversed(spots):
        query = query[:at] + "WITH * " + query[at:]
    return query if spots else None


_REPAIRED = ("NOTE: as written, FalkorDB silently lost rows (a path of variable length ending at a node from the MATCH just before). "
             "These are the full rows, from the same query with WITH * between the two MATCH.")
_NO_SOURCE = ("NO SOURCE in these rows. Before citing a tender or lot, return i.source from (:Buyer)-[i:ISSUED]->(t:Tender); "
              "the link cannot always be guessed from the id.")
_TENDER_ID = re.compile(r"[a-z0-9]{3}:\d+(?::\d+)?(?:#\d+)?")


def _same(a: list, b: list) -> bool:
    return len(a) == len(b) and sorted(map(_value, a)) == sorted(map(_value, b))


def _left_out(header: list[str], rows: list, shown: int) -> str:
    """What the rows not shown are about: counts by place, or else by the column that says it in the fewest values."""
    places = {n for e in _index().entries if e.label in PLACES for n in (e.name, e.key)}
    best = None
    for i, name in enumerate(header):
        values = [r[i] for r in rows if r[i] is not None]
        if not values or not all(isinstance(v, str) for v in values) or not 2 <= (kinds := len(set(values))) <= 60:
            continue
        # A place first (by name before code), then few values rather than many.
        rank = (sum(v in places for v in values) < 0.8 * len(values), values[0].isdigit(), kinds)
        if best is None or rank < best[0]:
            best = rank, i, name
    if not best:
        return ""
    _, i, name = best
    lost, seen = Counter(_short(r[i], 60) for r in rows[shown:]), {_short(r[i], 60) for r in rows[:shown]}
    listed = ", ".join(f"{v} {n}{'' if v in seen else ' (none shown)'}" for v, n in lost.most_common(15))
    return f" Not shown, by {name}: {listed}{f' and {len(lost) - 15} more' if len(lost) > 15 else ''}."


def _hint(message: str) -> str:
    low = message.lower()
    if "timed out" in low:
        return f"Stopped after {TIMEOUT_MS // 1000} s. Start from one node by its key, limit path length, or aggregate less."
    if "read-only" in low:
        return "Only reading is allowed."
    return ("This is FalkorDB, not Neo4j: no EXISTS { } or COUNT { } (use OPTIONAL MATCH and count, or a pattern in WHERE), no APOC, "
            "dates are ISO text and compare as text.")


def query_graph(cypher: str, params: dict | None = None, limit: int = 50) -> Result:
    """Run one read-only Cypher query."""
    if not cypher.strip():
        raise GraphSearchError("Give a Cypher query.")
    check_query(cypher, params)
    try:
        answer = _run(cypher, params)
        notes = []
        if safer := _with_between(cypher):
            try:
                other = _run(safer, params)
            except ResponseError:           # the check itself failed: the query as written stands
                other = answer
            if not _same(answer.result_set, other.result_set) and not re.search(r"\b(?:limit|skip|rand)\b", _bare(cypher), re.I):
                answer, notes = other, [_REPAIRED]
            elif len(other.result_set) > len(answer.result_set):
                answer, notes = other, [_REPAIRED]
    except RedisError as e:
        if not isinstance(e, ResponseError):
            raise
        raise GraphSearchError(f"{_short(e, 500)}\n{_hint(str(e))}") from e
    except ValueError as e:         # a parameter the client cannot write
        raise GraphSearchError(f"Parameter not accepted: {_short(e, 200)}") from e
    rows, header = answer.result_set, [str(h[1]) for h in answer.header]
    if not rows:
        used = set(re.findall(r"[:|]\s*([A-Z]\w*)", _bare(cypher)))
        unknown = used - set(KEYS) - RELATIONS
        return _answer(["No rows."] + ([f"Not in this graph: {', '.join(sorted(unknown))}."] if unknown else
                                       ["Check directions, keys and the exact spelling of values; names are best looked up with find_entity."]), [], 0)
    lines = [" | ".join(_short(_value(v)).replace("|", "/") for v in row) for row in rows[:limit]]
    if len(rows) >= SERVER_ROWS:
        notes.append(f"The database stopped at {SERVER_ROWS} rows: there may be more.")
    if "source" not in _bare(cypher).lower() and any(isinstance(v, str) and _TENDER_ID.fullmatch(v) for v in rows[0]):
        notes.append(_NO_SOURCE)
    result = _answer([f"{len(rows)} row(s)", " | ".join(header)], lines, len(rows), notes)
    if result.cut:
        # Said first as well as last: an agent once answered from a cut list without saying so.
        text = result.text.replace(f"{len(rows)} row(s)", f"INCOMPLETE: {result.rows} of {len(rows)} rows shown. See the end for what is missing.", 1)
        body, _, foot = text.rpartition("\nCUT: ")
        result.text = (f"{body}\nCUT: {foot.partition(chr(10))[0]}{_left_out(header, rows, result.rows)} Query the missing part "
                       f"(filter, or fewer columns) or say the list is partial.\n{foot.partition(chr(10))[2]}")
    return result
