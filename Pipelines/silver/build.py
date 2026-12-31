"""
Rebuild the silver layer: awards, open notices, buyers' plans, the link between them, bid openings, types of works, and major projects.

Everything is recomputed from the bronze tables and the hand-kept CSVs in seed/, and written in one transaction: the
same input gives the same tables, and a run that fails leaves the previous ones in place. No LLM, no network.

Usage:
    cd Pipelines
    uv run python -m silver.build              # rebuild, then print the report
    uv run python -m silver.build --review     # rebuild, then list what a person should look at
    uv run python -m silver.build --report     # counts and totals of the stored tables
"""

import argparse
import sys
from collections import defaultdict

from dotenv import load_dotenv

load_dotenv()

from db import pg
from silver import awards, openings, plan_match, project_match, upcoming, work_types
from tenders.plan_links import Notice, _provinces

# Parents first; the order in which rows are written.
TABLES = ("buyers", "tenders", "tender_notices", "lots", "companies", "company_names", "lot_winners", "open_notices",
          "open_lots", "plans", "planned_contracts", "plan_checks", "plan_links",
          "openings", "opening_lots", "bids", "bid_companies", "work_types", "projects", "project_links")


def _award_notices(sources: list, tenders: list[tuple], lots: list[tuple]) -> list[tuple[str, Notice]]:
    """Each awarded or failed tender, as the plan matcher wants it: silver amounts, and the year bids were opened."""
    opened = {t[0]: t[7] or t[8] for t in tenders}       # opening_date, else first_published
    amounts = defaultdict(list)
    for l in lots:
        if l[3] == "awarded":
            amounts[l[0]].append(l[4])
    return [(t, Notice("award", n.org, n.ref, n.buyer, n.title, opened[t], _provinces(",".join(n.provinces)),
                       float(sum(amounts[t])) if amounts[t] and all(amounts[t]) else None)) for t, n in sources]


def build(conn) -> dict[str, list]:
    review: dict[str, list] = defaultdict(list, {openings.PROVEN: []})        # the best supported, so listed first
    out, sources = awards.build(conn, review)
    out = defaultdict(list, out)
    buyers = upcoming.Buyers(out["buyers"])
    opened = upcoming.open_rows(conn, buyers, out["tenders"], out)
    planned, newest = upcoming.plan_rows(conn, buyers, out, review)
    openings.opening_rows(conn, buyers, out, review)
    out["buyers"] = list(buyers.rows.values())
    plan_match.match_rows(_award_notices(sources, out["tenders"], out["lots"]) + opened, planned, newest, buyers.national, out, review)
    out["work_types"] = work_types.type_rows(out["tenders"], out["open_notices"], out["planned_contracts"], out["openings"])
    project_match.match_rows(out, review, project_match.judgements(conn))
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("TRUNCATE " + ", ".join(f"silver.{t}" for t in TABLES))
        for t in TABLES:
            if out[t]:
                cur.executemany(f"INSERT INTO silver.{t} VALUES ({', '.join(['%s'] * len(out[t][0]))})", out[t])
    return review


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="only print the counts of the stored tables")
    ap.add_argument("--review", action="store_true", help="rebuild, then list what a person should look at")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        if not args.report:
            for title, found in build(conn).items():
                print(f"{title}: {len(found)}")
                if args.review:
                    print("".join(f"  {x}\n" for x in found), end="")
        for part in (awards, upcoming, plan_match, openings, work_types, project_match):
            part.report(conn)
