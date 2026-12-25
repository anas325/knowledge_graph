"""
Link a published notice (award result or open consultation) to the planned contract it came from, by rules.

The portal gives no common identifier between a plan and a notice, so the link rests on:

1. The buyer: only plans of the same buyer are compared (the ANEP offices count as one).
2. The words of the title against those of the plan line. Rare words weigh more than common ones; words of the
   buyer's name and of tender boilerplate count for nothing. Small spelling and OCR differences are accepted.
3. What must not differ: road number, kilometre range, lot, zone, tranche, province. A plan line for a study, an
   inspection or a purchase is not the works it supports, even when it repeats their title. Works of another
   type (painting, replacement, demolition...) weaken the link.
4. The year: a line planned for a later year than the notice is not its origin.
5. The amounts, as a check: more than three times apart weakens the link, within 2% of each other strengthens it.

A link is "clear" or "likely"; a notice with neither has a reason (see Outcome). One planned contract can have several
notices (lots, or a tender launched again) and one notice several lines (the same line split into lots).

Computed when read, like the places: nothing is stored. The stored notices are a sample of results plus what is
open now, so a planned contract without a link is NOT proof that it was never published.

Usage:
    cd Pipelines
    uv run python -m tenders.plan_links             # coverage by outcome
    uv run python -m tenders.plan_links --list      # every link, to check by hand (--missed: notices without one)
"""

import argparse
import math
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from difflib import get_close_matches
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()

from db import pg
from seed.match import Match, _by_code
from tenders.extract import PROMPT_VERSION, _llm_cfg, settled_lots
from tenders.parser import detail_title, parse_list_page, parse_lots, parse_open_card
from tenders.plan_items import VERSION as ITEMS_VERSION
from tenders.plan_places import _flat, plan_place
from tenders.upcoming import _cfg

CLEAR, LIKELY = 0.72, 0.50      # share of the two titles' weight in common
MIN_WEIGHT = 5.0                # shared weight below this is a coincidence ("travaux d'entretien")
MAX_RATIO = 3.0                 # between planned and published amount

_STOP = set("""de du des la le les l d et en au aux a pour par sur dans un une n no lot lots unique travaux travux ravaux
    relatif relatifs relative sis sise sises ainsi que ou y compris cadre divers diverses differents differentes suivant suivants
    suivante suivantes province prefecture commune communes communale region casablanca settat territoriale territoire ses son sa
    leur objet marche realisation execution relevant profit compte niveau projet""".split())
_BOILERPLATE = re.compile(r"\b(?:lot unique\b|reserve (?:a|aux) .*(?:entreprise|entrepreneur|cooperative|pme).*|marche (?:a prix|au forfait).*)")
_SHORT = [(r"\baep\b", "alimentation eau potable"), (r"\bgc\b", "genie civil"), (r"\bup\b", "unite production"),
          (r"\bdpa\b", "direction provinciale agriculture"), (r"\bdeux\b", "2"), (r"\btrois\b", "3"), (r"\bquatre\b", "4"),
          (r"\b(rn|rr|rp) (\d+)\b", r"\1\2"), (r"\broute (?:nationale|regionale|provinciale) (?:n )?(\d+)\b", r"rx\1")]
# Planned services and purchases around the works. "Fourniture et pose" is works.
_SUPPORT = re.compile(r"\b(etudes?|controles?|essais|suivi|assistance|gardiennage|nettoyage|topographi\w*|coordination|architecte)\b")
_PURCHASE = re.compile(r"\b(achats?|acquisitions?|fournitures?|location)\b")
_INSTALL = re.compile(r"\b(pose|installation|mise en (?:service|place)|travaux)\b")
_ROAD = re.compile(r"\b(?:rn|rr|rp|rx)(\d+)\b")
_PK = re.compile(r"\bpk ?(\d+) (\d{3})\b(?: \w+){0,3}? pk ?(\d+) (\d{3})\b")
_LOT = re.compile(r"\blots? (?:n )?0*(\d+)\b(?! lots?\b)")
_ZONE = re.compile(r"\bzone (\d+)\b")
_TRANCHE = re.compile(r"\b(?:tranche|tr) (?:n )?0*(\d)\b|\b(\d) ?(?:er|ere|e|eme|em|nd|nde) tranche\b")
_TYPES = [re.compile(rf"\b(?:{rx})") for rx in (
    r"entretien|maintenance|repar|refection|remise en etat|renov|rehabilit|nettoyage", r"amenag|reamenag|mise a niveau|rehabilit|construct|creation|extension",
    r"remplac|renouvel", r"peinture", r"demoli")]
_TYPE_WORD = re.compile(r"entret|mainten|repar|refect|remis|etat|renov|rehabil|nettoy|r?e?amenag|mise|constru|creat|exten|rempla|renouv|"
                        r"peintur|demoli|install|fournit|pose|couran|\d")
_ARABIC = re.compile(r"[\u0621-\u064a]")


@dataclass
class Planned:
    key: tuple[str, str, int]       # org_acronyme, plan_id, item
    buyer: str
    year: int | None
    category: str | None
    section: str | None
    object: str
    place: str | None
    estimate: float | None
    month_from: str | None
    month_to: str | None


@dataclass
class Notice:
    kind: str                       # award | open
    org: str
    ref: str
    buyer: str
    title: str
    published: date | None          # for an award, when the result (not the tender) went online
    provinces: frozenset[str]       # the portal's place of execution
    amount: float | None            # award: sum of the awarded lots; open: buyer's estimate
    outcomes: set[str] = field(default_factory=set)     # award: outcomes of its lots


@dataclass
class Link:
    notice: Notice
    outcome: str                    # clear | likely | no match | plan names no works | plan in Arabic | plan unreadable | no plan
    score: float = 0.0
    items: list[Planned] = field(default_factory=list)
    how: str = ""


def buyer_key(org: str, buyer: str) -> tuple[str, str]:
    """Same buyer on both sides. A plan's buyer is written 'RCO / CUS - Commune urbaine de SETTAT'."""
    flat = _flat(re.sub(r"^[^-]*/[^-]* - ", "", buyer))
    if re.search(r"\banep\b|agence nationale des equipements publics", flat):
        return org, "anep"
    return org, re.sub(r"^(?:commune|arrondissement|municipalite)(?: urbaine| rurale| territoriale)?(?: de| d)? ", "", flat)


@lru_cache(maxsize=20_000)
def _text(s: str) -> str:
    s = _BOILERPLATE.sub(" ", _flat(s))
    s = re.sub(r"\b(rn|rr|rp) ?(\d+)", r"\1 \2 ", s)
    s = re.sub(r"\bpk ?(?=\d)", "pk ", s)
    for rx, new in _SHORT:
        s = re.sub(rx, new, s)
    return " ".join(s.split())


def _words(text: str) -> frozenset[str]:
    out = set()
    for w in text.split():
        if w in _STOP or (len(w) < 2 and not w.isdigit()):
            continue
        out.add((w.lstrip("0") or "0") if w.isdigit() else re.sub(r"(?<=...)(?:es|s|x|e)$", "", w)[:8])
    return frozenset(out)


def _numbers(rx: re.Pattern, text: str) -> set[int]:
    return {int(next(g for g in m.groups() if g)) for m in rx.finditer(text)}


def _ranges(text: str) -> list[tuple[int, int]]:
    out = [(int(a) * 1000 + int(b), int(c) * 1000 + int(d)) for a, b, c, d in _PK.findall(text)]
    return [(min(r), max(r)) for r in out]


def _differs(plan: str, notice: str) -> str | None:
    """The hard fact on which the two texts disagree, if any."""
    if set(_SUPPORT.findall(plan)) - set(_SUPPORT.findall(notice)):
        return "study, inspection or service"
    if _PURCHASE.search(plan) and not _PURCHASE.search(notice) and not _INSTALL.search(plan):
        return "purchase"
    a, b = _numbers(_ROAD, plan), _numbers(_ROAD, notice)
    if a and b and len(a & b) * 2 < min(len(a), len(b)):
        return "road"
    ra, rb = _ranges(plan), _ranges(notice)
    if ra and rb and not any(min(x[1], y[1]) - max(x[0], y[0]) >= 0.5 * min(x[1] - x[0], y[1] - y[0]) > 0
                             for x in ra for y in rb):
        return "kilometres"
    for name, rx in (("lot", _LOT), ("zone", _ZONE), ("tranche", _TRANCHE)):
        a, b = _numbers(rx, plan), _numbers(rx, notice)
        if a and b and not a & b:
            return name
    return None


def _other_works(plan: str, notice: str) -> bool:
    a, b = ({n for n, rx in enumerate(_TYPES) if rx.search(t)} for t in (plan, notice))
    return bool(a and b and not a & b)


def _province(m: Match) -> str | None:
    """Province of a place that the plan line itself names (not one deduced from the buyer)."""
    if m.outcome not in ("commune", "province_only") or "buyer" in (m.how or ""):
        return None
    return _flat(_by_code()[m.code]["province"] if m.outcome == "commune" else m.name)


def _spelled(missing: set[str], words: frozenset[str]) -> dict[str, str]:
    """Words of the plan that are a misprint of a word of the notice: 'geratoir' -> 'giratoir'."""
    out = {}
    for w in missing:
        if len(w) >= 6 and not w.isdigit():
            near = get_close_matches(w, [x for x in words if abs(len(x) - len(w)) <= 1 and not x.isdigit()], 1, 0.8)
            if near:
                out[w] = near[0]
    return out


class Matcher:
    def __init__(self, items: list[Planned], titles: list[str], national: frozenset[str]):
        self.by_buyer: dict[tuple[str, str], list[Planned]] = defaultdict(list)
        self.national, self.text, self.words = national, {}, {}
        count: Counter[str] = Counter()
        for i in items:
            self.by_buyer[buyer_key(i.key[0], i.buyer)].append(i)
            own = _text(i.object)
            full = " ".join([_text(i.section or ""), own, _text(i.place or "")])
            self.text[i.key], self.words[i.key] = (own, full), (_words(own), _words(full))
            count.update(self.words[i.key][1])
        for t in titles:
            count.update(_words(_text(t)))
        n = len(items) + len(titles)
        self.weight = lambda ws: sum(math.log(n / (1 + count[w])) for w in ws)

    def _score(self, i: Planned, words: frozenset[str], buyer: frozenset[str], fix: bool) -> tuple[float, float, float]:
        """(likeness, weight of the shared words, share of the plan line found in the title)."""
        own, full = (w - buyer for w in self.words[i.key])
        if not own or not words:
            return 0.0, 0.0, 0.0
        if fix and (spelled := _spelled(full - words, words)):
            own, full = (frozenset(spelled.get(w, w) for w in s) for s in (own, full))
        shared = self.weight(full & words)
        plan, notice = self.weight(own & words) / self.weight(own), shared / self.weight(words)
        if all(_TYPE_WORD.match(w) for w in own & words):       # "remise en état" of something else
            return 0.0, 0.0, 0.0
        # A short plan line fully found in a long title counts for more than the reverse.
        return max(2 * plan * notice / (plan + notice), 0.65 * plan if shared >= 2 * MIN_WEIGHT else 0), shared, plan

    def link(self, n: Notice, excluded: frozenset = frozenset()) -> Link:
        """`excluded`: keys of plan lines that a person ruled out for this notice."""
        items = [i for i in self.by_buyer.get(buyer_key(n.org, n.buyer), []) if i.key not in excluded]
        if not items:
            return Link(n, "no plan")
        text = _text(n.title)
        buyer = _words(_text(re.sub(r"^.* - (?=AMENAGEMENT PROVISOIRE)", "", n.buyer)))
        words = _words(text) - buyer
        year = n.published.year if n.published else None
        rough = sorted(((self._score(i, words, buyer, False)[0], i.key, i) for i in items
                        if not (i.year and year and i.year > year)), key=lambda x: (-x[0], x[1]))[:25]
        found = []
        for _, _, i in rough:
            score, shared, covered = self._score(i, words, buyer, True)
            plan = self.text[i.key][0]
            same_amount = bool(i.estimate and n.amount and abs(i.estimate / n.amount - 1) <= 0.02)
            if score < 0.35 and not (same_amount and covered > 0.9) or shared < MIN_WEIGHT or _differs(plan, text):
                continue
            how = [f"title {score:.0%}"]
            if _other_works(plan, text):
                score, how = score * 0.75, how + ["another type of works"]
            roads = _numbers(_ROAD, plan), _numbers(_ROAD, text)
            same = len(roads[0] & roads[1]) * 2 > len(roads[0] | roads[1]) and _ranges(plan) and _ranges(text)
            if same:                    # same road, same stretch: the numbers settle it
                score, how = max(score, CLEAR), how + ["same road and kilometres"]
            elif _numbers(_LOT, plan) & _numbers(_LOT, text) and shared >= 2 * MIN_WEIGHT:
                score, how = max(score, CLEAR), how + ["same lot of the project"]
            if same_amount:
                score, how = max(score, LIKELY) + 0.1, how + ["same amount"]
            if score < LIKELY:
                continue
            place = plan_place(i.buyer, i.place, i.section, i.object, self.national)
            if place.outcome == "outside_region" or (
                    n.provinces and (named := _province(place)) and named not in n.provinces):
                continue
            found.append((score, i, how))
        if not found:
            return Link(n, self._why_not(items))
        found.sort(key=lambda x: (-x[0], x[1].key))
        score, best, how = found[0]
        same = lambda i: re.sub(r"\W|\d", "", _flat(i.object)) == re.sub(r"\W|\d", "", _flat(best.object))
        group = [i for s, i, _ in found if same(i) and s >= score - 0.05]
        latest = max((i.year or 0 for i in group))
        group = [i for i in group if (i.year or 0) == latest]
        rank = 2 if score >= CLEAR else 1
        if any(s >= score - 0.05 and not same(i) for s, i, _ in found[1:]):
            rank, how = min(rank, 1), how + ["another line is close"]
        planned = sum(i.estimate or 0 for i in group)
        if planned and n.amount and not 1 / MAX_RATIO <= max(planned / n.amount, 1e-9) <= MAX_RATIO:
            rank, how = rank - 1, how + [f"amounts far apart: planned {planned:,.0f}, notice {n.amount:,.0f}"]
        if rank < 1:
            return Link(n, "no match", how="; ".join(how))
        return Link(n, "clear" if rank == 2 else "likely", score, group, "; ".join(how))

    @staticmethod
    def _why_not(items: list[Planned]) -> str:
        """Could this plan have matched at all?"""
        works = [i for i in items if i.category in ("travaux", None)]
        arabic = [i for i in works if _ARABIC.search(i.object)]
        latin = [i for i in works if i not in arabic and len(_words(_flat(i.object))) >= 2
                 and not re.search(r"gardiennage|^services$", _flat(i.object))]
        if len(arabic) > len(latin):
            return "plan in Arabic"
        return "no match" if latin else "plan names no works"


# --- reading -----------------------------------------------------------------------------

def planned_contracts(conn) -> list[Planned]:
    rows = conn.execute(
        """SELECT i.org_acronyme, i.plan_id, i.item, p.buyer, i.budget_year, i.category, i.section, i.object, i.place,
                  i.estimate::float, i.month_from, i.month_to
           FROM tender_plan_items i JOIN tender_plans_raw p USING (org_acronyme, plan_id)
           WHERE i.version = %s ORDER BY 1, 2, 3""", (ITEMS_VERSION,)).fetchall()
    return [Planned((r[0], r[1], r[2]), *r[3:]) for r in rows]


def _provinces(places: str) -> frozenset[str]:
    return frozenset(_flat(p) for p in places.split(",") if p.strip())


def notices(conn) -> list[Notice]:
    """Every stored award result, and every open consultation ever stored (newest version)."""
    out = []
    for org, ref, card_html, detail, result in conn.execute(
            """SELECT n.org_acronyme, n.ref_consultation, n.list_html, n.detail_html, e.result
               FROM tender_notices_raw n LEFT JOIN tender_extractions e
                 ON (e.org_acronyme, e.ref_consultation, e.model, e.prompt_version)
                  = (n.org_acronyme, n.ref_consultation, %s, %s)""",
            (_llm_cfg(None)["model"], PROMPT_VERSION)):
        card, (title, online) = parse_list_page(f"<div>{card_html}</div>")[0], detail_title(detail)
        lots = settled_lots(result) if result else []
        won = [l["amount_mad"] for l in lots if l["outcome"] == "awarded"]
        out.append(Notice("award", org, ref, card.buyer, title or card.objet, online and online.date(),
                          _provinces(card.places), sum(won) if won and all(won) else None, {l["outcome"] for l in lots}))
    for org, ref, card_html, detail, lots_html in conn.execute(
            """SELECT DISTINCT ON (org_acronyme, ref_consultation) org_acronyme, ref_consultation, list_html,
                      detail_html, lots_html
               FROM tender_open_raw ORDER BY org_acronyme, ref_consultation, fetched_at DESC"""):
        card, (title, online) = parse_list_page(f"<div>{card_html}</div>")[0], detail_title(detail)
        lots = [l.estimate_mad for l in parse_lots(lots_html) if l.estimate_mad] if lots_html else []
        out.append(Notice("open", org, ref, card.buyer, title or card.objet, online and online.date(),
                          _provinces(card.places), parse_open_card(card_html).estimate_mad or sum(lots) or None))
    return out


def plan_links(conn) -> list[Link]:
    found = notices(conn)
    matcher = Matcher(planned_contracts(conn), [n.title for n in found], frozenset(_cfg()["plans"]["extra_buyers"]))
    return [matcher.link(n) for n in found]


def report(listing: bool, missed: bool) -> None:
    with pg.connect() as conn:
        links = plan_links(conn)
    if listing or missed:
        for l in sorted(links, key=lambda l: (l.outcome, -l.score, l.notice.ref)):
            if not (listing if l.items else missed):
                continue
            n = l.notice
            print(f"{l.outcome.upper()} {n.kind} {n.ref} {n.published} {(n.amount or 0) / 1e6:.2f}M  {n.buyer[:60]}\n"
                  f"    N: {n.title[:300]}")
            for i in l.items:
                print(f"    P: {i.object[:300]}  [{i.key[1]}/{i.key[2]}, {i.month_from or i.year}, "
                      f"{(i.estimate or 0) / 1e6:.2f}M] {i.place or ''}")
            if l.how:
                print(f"    {l.how}")
        print()
    kinds = ("award", "open")
    print(f"{'':28}{'award results':>14}{'open notices':>14}")
    for name in ("clear", "likely", "no match", "plan in Arabic", "plan names no works", "no plan"):
        print(f"{name:28}" + "".join(f"{sum(l.outcome == name and l.notice.kind == k for l in links):14}" for k in kinds))
    print(f"{'total':28}" + "".join(f"{sum(l.notice.kind == k for l in links):14}" for k in kinds))
    linked = [l for l in links if l.items]
    usable = [l for l in links if l.items or l.outcome == "no match"]
    print(f"\nLinked: {len(linked)}/{len(links)} notices; {len(linked)}/{len(usable)} of those whose buyer has a readable plan of works")
    by_item = defaultdict(list)
    for l in linked:
        by_item[l.items[0].key].append(l.notice)
    print(f"Planned contracts with a notice: {len({i.key for l in linked for i in l.items})}; "
          f"with several notices (lots, or launched again): {sum(len(v) > 1 for v in by_item.values())}")
    print("These notices are a sample of results and the tenders open now: a contract without a link may have been published.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="every link, with both texts")
    ap.add_argument("--missed", action="store_true", help="every notice without a link")
    args = ap.parse_args()
    report(args.list, args.missed)
