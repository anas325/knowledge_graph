"""Which planned contract did each award and open notice come from? Rows of silver.plan_checks and silver.plan_links.

The matching rules are those of tenders/plan_links.py, fed with silver values: corrected amounts, the year bids were
opened, cleaned plan lines. A notice is compared only with lines planned for its own year or before. Decisions taken
by a person are in seed/plan_link_decisions.csv ("same" links, "different" rules a line out).
"""

import csv
from collections import defaultdict
from pathlib import Path

from tenders.plan_links import MIN_WEIGHT, Matcher, Notice, Planned, _differs, _text, _words, buyer_key

DECISIONS = Path(__file__).parents[1] / "seed" / "plan_link_decisions.csv"
OUTCOMES = {"no match": "not_in_plan", "plan in Arabic": "plan_in_arabic", "plan names no works": "plan_names_no_works", "no plan": "no_plan"}
NEAR = 0.40             # likeness from which a person should look at an unlinked pair


def _decisions(newest: dict[str, str]) -> dict[tuple[str, str], dict[tuple, str]]:
    """A decision about a line that a newer plan repeats holds for the newer line."""
    out = defaultdict(dict)
    with DECISIONS.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["decision"] not in ("same", "different"):
                raise ValueError(f"plan_link_decisions.csv: unknown decision {r['decision']}")
            planned_id = ":".join((r["org_acronyme"], r["plan_id"], r["item"]))
            org, plan, item = newest.get(planned_id, planned_id).split(":")
            out[(r["org_acronyme"], r["ref_consultation"])][(org, plan, int(item))] = r["decision"]
    return out


def match_rows(notices: list[tuple[str, Notice]], planned: list[Planned], newest: dict[str, str], national: frozenset[str],
               out: dict[str, list], review: dict[str, list]) -> None:
    matcher, by_key, decided = Matcher(planned, [n.title for _, n in notices], national), {i.key: i for i in planned}, _decisions(newest)
    if missing := {k for d in decided.values() for k in d} - by_key.keys():
        raise ValueError(f"plan_link_decisions.csv names plan lines that do not exist or are unusable: {sorted(missing)}")
    if missing := decided.keys() - {(n.org, n.ref) for _, n in notices}:
        raise ValueError(f"plan_link_decisions.csv names notices that are not a tender's source: {sorted(missing)}")
    for key, n in notices:
        choice = decided.get((n.org, n.ref), {})
        year = n.published.year if n.published else None
        lines = matcher.by_buyer.get(buyer_key(n.org, n.buyer), [])
        same = [by_key[k] for k, d in choice.items() if d == "same"]
        if same:
            outcome, score, how, items = "clear", None, "read by hand", same
        elif lines and year and all(i.year and i.year > year for i in lines):
            outcome, score, how, items = "no_plan_for_year", None, None, []
        else:
            link = matcher.link(n, frozenset(choice))
            outcome, items, how = OUTCOMES.get(link.outcome, link.outcome), link.items, link.how or None
            score = round(link.score, 3) if items else None
            if not items and outcome == "not_in_plan":
                _near(matcher, n, year, frozenset(choice), review)
            if outcome == "likely":
                review["plan links to confirm"].append(f"{n.kind} {key} {n.title[:120]}\n      = {items[0].key[1]}/{items[0].key[2]} {items[0].object[:120]}\n      {how}")
        out["plan_checks"].append((n.kind, key, year, outcome, score, how))
        out["plan_links"] += [(n.kind, key, ":".join(map(str, i.key))) for i in items]


def _near(matcher: Matcher, n: Notice, year: int | None, excluded: frozenset, review: dict[str, list]) -> None:
    """The best line that the rules refused although nothing contradicts it."""
    text = _text(n.title)
    buyer = _words(_text(n.buyer))
    best = None
    for i in matcher.by_buyer[buyer_key(n.org, n.buyer)]:
        if i.key in excluded or (i.year and year and i.year > year):
            continue
        score, shared, _ = matcher._score(i, _words(text) - buyer, buyer, True)
        if score >= NEAR and shared >= MIN_WEIGHT and not _differs(matcher.text[i.key][0], text) and (not best or score > best[0]):
            best = score, i
    if best:
        i = best[1]
        review["possible plan links the rules refused"].append(
            f"{n.kind} {n.org}/{n.ref} {(n.amount or 0) / 1e6:.2f}M {n.title[:130]}\n      ? {i.key[1]}/{i.key[2]} "
            f"{i.month_from or i.year} {(i.estimate or 0) / 1e6:.2f}M {i.object[:130]} ({best[0]:.0%})")


# --- report --------------------------------------------------------------------------------

def report(conn) -> None:
    q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    print("\n=== Was it in the buyer's plan? ===")
    print(f"  {'':22}{'awards':>8}{'open':>8}")
    for o, a, b in q("""SELECT outcome, count(*) FILTER (WHERE kind = 'award'), count(*) FILTER (WHERE kind = 'open')
                        FROM silver.plan_checks GROUP BY 1 ORDER BY 2 DESC"""):
        print(f"  {o:22}{a:8}{b:8}")
    lines, amount = q("""SELECT count(*), sum(estimate_mad) FROM silver.planned_contracts
                         WHERE planned_id IN (SELECT planned_id FROM silver.plan_links)""")[0]
    print(f"  planned contracts with a notice: {lines} ({float(amount or 0) / 1e6:,.0f} M MAD where estimated)")
