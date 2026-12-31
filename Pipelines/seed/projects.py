"""Check the list of known major projects (seed/projects.csv) and which tenders it finds.

The matching is silver/project_match.py; silver.build stores its result. This reads the stored silver tables with
today's CSVs, so a new pattern can be tried without a rebuild.

Usage: uv run python -m seed.projects            # check the CSV, count what each project matches
       uv run python -m seed.projects --titles   # and list the titles, to read them by eye
       uv run python -m seed.projects --check    # compare the links with the titles labelled by hand (docs/journal)
       uv run python -m seed.projects --review   # tenders near a project, to decide in project_link_decisions.csv
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from db import pg
from silver.project_match import KINDS, SEED, Matcher, ancestors, read_projects, stored_rows

STATUSES = {"", "announced", "in_progress", "completed", "paused"}
READINGS = Path(__file__).parents[2] / "docs" / "journal" / "2026-12-28-project-links-readings.csv"
# Portal notices that are not in silver: titles only, drawn after the match words were written.
UNSEEN = [READINGS.with_name(n) for n in ("2026-12-28-project-links-unseen-readings.csv", "2026-12-29-project-words-portal-readings.csv",
                                               "2026-12-29-project-review-list-readings.csv", "2026-12-29-project-retest-batch4-readings.csv",
                                               "2026-12-30-project-judge-prompt-v2-readings.csv")]
MIN_RIGHT, MIN_FOUND = 0.98, 0.95       # the gate
LABELLED = "2026-12-28"                 # the labels know only the projects listed by then: later ones are left out of the comparison


def problems(projects: list[dict]) -> list[str]:
    def column(name: str, *fields: str) -> set[str]:
        with (SEED / name).open(encoding="utf-8") as f:
            return {r[field] for r in csv.DictReader(f) for field in fields}

    def is_regex(text: str) -> bool:
        try:
            return bool(re.compile(text))
        except re.error:
            return False

    sectors, places = column("sectors.csv", "sector"), column("communes.csv", "code", "province_code")
    parent = {p["project_id"]: p.get("part_of") or "" for p in projects}
    found, seen = [], set()
    for p in projects:
        pid = p["project_id"]
        if None in p or None in p.values():
            found.append(f"{pid}: wrong number of columns")
            continue
        up = ancestors(pid, parent)
        checks = [(pid in seen, "repeated id"), (p["sector"] not in sectors, "unknown sector"),
                  (p["code"] and p["code"] not in places, "unknown place code"),
                  (p["status"] not in STATUSES, "unknown status"), (not p["source"], "no source"),
                  (p["budget_mad"] and not p["budget_mad"].isdigit(), "budget is not a number"),
                  (p["part_of"] and p["part_of"] not in parent, "part of an unknown project"), (pid in up, "part of itself"),
                  (not is_regex(p["match"]) or not is_regex(p["exclude"]), "match or exclude is not a regular expression")]
        found += [f"{pid}: {text}" for bad, text in checks if bad]
        seen.add(pid)
    return found


def compare(rows: list[tuple]) -> bool:
    """Links against the labels. Right = share of links that the label has; found = share of labels that are linked."""
    with READINGS.open(encoding="utf-8") as f:
        labels = list(csv.DictReader(f))
    got = defaultdict(dict)
    later = {p["project_id"] for p in read_projects() if p["checked_on"] > LABELLED}
    for kind, key, pid, outcome, how, _ in (r for r in rows if r[2] not in later):
        got[kind, key][pid] = f"{outcome}, {how}"
    tally, errors = defaultdict(Counter), []
    for r in labels:
        want, have = set(r["projects"].split()), got[r["kind"], r["item_key"]]
        big = float(r["amount_m_mad"] or 0) >= 20
        if r["certain"] == "no":
            errors.append(f"  unclear  {r['kind']} {r['item_key']}: linked to {', '.join(have) or 'nothing'}; {r['note']}: {r['title'][:90]}")
            continue
        for pid in want | set(have):
            result = "right" if pid in want and pid in have else "wrong" if pid in have else "missed"
            for group in ("all", r["kind"], "drawn as " + r["drawn_as"], *(["20M MAD or more"] if big else []),
                          *([have[pid]] if pid in have else [])):
                tally[group][result] += 1
            if result != "right":
                errors.append(f"  {result:8} {r['kind']} {r['item_key']} {r['amount_m_mad']} {pid} ({have.get(pid, 'no link')}): {r['title'][:110]}")
    print(f"{len(labels)} labelled titles\n{'':28}{'right':>7}{'wrong':>7}{'missed':>8}{'links right':>13}{'labels found':>14}")
    share = lambda a, b: f"{a / (a + b):.1%}" if a + b else "-"  # noqa: E731
    for group, t in sorted(tally.items(), key=lambda x: x[0] != "all"):
        print(f"{group:28}{t['right']:7}{t['wrong']:7}{t['missed']:8}{share(t['right'], t['wrong']):>13}{share(t['right'], t['missed']):>14}")
    print("\n".join(errors))
    t = tally["all"]
    passed = t["right"] >= MIN_RIGHT * (t["right"] + t["wrong"]) and t["right"] >= MIN_FOUND * (t["right"] + t["missed"])
    print(f"\nGate ({MIN_RIGHT:.0%} right, {MIN_FOUND:.0%} found): {'passed' if passed else 'NOT passed'}")
    return passed


def compare_unseen() -> None:
    """The title words alone on titles outside silver: linked, only put on the review list, or lost."""
    m = Matcher([p for p in read_projects() if p["checked_on"] <= LABELLED])
    for path in UNSEEN:
        t, lost = Counter(), []
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                got = m.precise(m.named(r["title"]))
                got = set(got) if m.related(got) else set()
                listed = set() if got else set(m.precise(m.near(r["title"])))
                if r["certain"] == "no":
                    t["unclear"] += 1
                    t["unclear, on the list"] += bool(listed)
                    continue
                want = set(r["projects"].split())
                t["linked right"] += len(want & got)
                t["linked wrong"] += len(got - want)
                t["on the list"] += len((want - got) & listed)
                t["on the list for nothing"] += bool(listed) and not want & listed
                lost += [f"  lost {r['item_key']} {p}: {r['title'][:110]}" for p in want - got - listed]
        print(f"\n{path.name}\n  " + ", ".join(f"{n} {k}" for k, n in t.items()) + f", {len(lost)} lost")
        print("\n".join(lost), end="")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--titles", action="store_true", help="list the matched titles")
    ap.add_argument("--check", action="store_true", help="compare with the titles labelled by hand")
    ap.add_argument("--review", action="store_true", help="list the tenders near a project that nobody has decided")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    projects = read_projects()
    if errors := problems(projects):
        sys.exit("\n".join([f"{len(errors)} problems in projects.csv", *errors]))
    with pg.connect() as conn:
        review: dict[str, list] = defaultdict(list)
        rows = stored_rows(conn, review)
        titles = {(k, i): t for k, i, t in conn.execute("""SELECT 'award', tender_id, title FROM silver.tenders UNION ALL
            SELECT 'open', notice_id, title FROM silver.open_notices UNION ALL
            SELECT 'planned', planned_id, concat_ws(' // ', project, object) FROM silver.planned_contracts""")}
    if args.check:
        passed = compare(rows)
        compare_unseen()
        sys.exit(not passed)
    if args.review:
        for heading, found in review.items():
            print(f"{heading}: {len(found)}")
            print("".join(f"  {x}\n" for x in found))
        return
    count = Counter((pid, kind) for kind, _, pid, *_ in rows)
    print(f"{len(projects)} projects, 0 problems\n{'project':32}{'awards':>8}{'open':>6}{'planned':>9}")
    for p in projects:
        pid = p["project_id"]
        print(f"{pid:32}{count[pid, 'award']:>8}{count[pid, 'open']:>6}{count[pid, 'planned']:>9}")
        if args.titles:
            for kind, key, _, outcome, how, words in sorted((r for r in rows if r[2] == pid), key=lambda r: KINDS.index(r[0])):
                print(f"    {kind} {key} [{how}: {words}]: {titles[kind, key][:150]}")
    print("\nTo review: " + (", ".join(f"{len(v)} {k}" for k, v in review.items()) or "nothing"))


if __name__ == "__main__":
    main()
