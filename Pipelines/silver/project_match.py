"""Which major project does each tender belong to? Rows of silver.projects and silver.project_links.

The projects are those of seed/projects.csv, entered by hand. No LLM ever links a tender. Evidence, strongest first:

1. A decision taken by a person, in seed/project_link_decisions.csv ("same" links, "different" rules the project out, "none"
   with an empty project_id says that the tender belongs to no project of the list).
2. The words of the title: `match` and `exclude` are regular expressions on project_key(title).
3. A clear plan link: when only one of the notice and its planned contract names a project, the other takes it (likely).
4. The project column of the buyer's plan, when the line itself names no project (likely): a plan can repeat a project's
   name on the lines of other works.

A project can be part of another (`part_of`). Only the most precise projects are stored: the whole is reached through
its parts, so nothing is counted twice. A title naming projects that have nothing in common gets no link and goes to
the review list. So does a title without a link that has the loose words of a project (`near`), or a misspelling of its
rare words. It stays there until seed/project_link_decisions.csv says "same" or "different". The answers of an LLM
(tenders/project_judge.py) can feed the list too, but are switched off (JUDGE_ON_LIST): most were wrong.

Every award and open notice of BIG MAD or more gets an answer: a project, or "none". Those without one are listed too.
"""

import csv
import difflib
import html
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

from common.names import normalize_name

SEED = Path(__file__).parents[1] / "seed"
PROJECTS, DECISIONS = SEED / "projects.csv", SEED / "project_link_decisions.csv"
KINDS = ("award", "open", "planned")

_SMALL = re.compile(r"\b(?:de|du|des|d|la|le|les|l|a|au|aux)\b")
_SAME = [(r"\broute regionale(?: cotiere)?(?: rr)?(?= ?\d| rr)", "rr"), (r"\broute nationale(?: rn)?(?= ?\d| rn)", "rn"),
         (r"\broute provinciale(?: rp)?(?= ?\d| rp)", "rp"), (r"\b(rr|rn|rp)(?: \1)?(?: n)? ?(?=\d)", r"\1"),
         (r"\b(?:oulad|ouled)\b", "oulad"), (r"\bzmamra\b", "zemamra")]
TO_DECIDE = "tenders near a project, to decide"      # heading of the review list
JUDGE_PROMPT = "project-judge-v1"      # version of the prompt in tenders/project_judge.py whose answers are read
JUDGE_ON_LIST = False  # its "same" answers on the review list; off since 2026-12-30: 62-80% were wrong on fresh titles
BIG = 20_000_000
RARE = 25               # a word in more titles than this says nothing about a project
LLM_SAYS = "an LLM thinks so, quoting "
ALIKE = 0.85            # likeness of two spellings of a rare word


class ToDecide(NamedTuple):
    """One tender of the review list. Printed as text by the commands, read field by field by monitor/review.py."""
    kind: str
    item_key: str
    near: dict[str, str]    # project -> why it is close
    text: str

    def __str__(self) -> str:
        return self.text


def read_projects() -> list[dict]:
    with PROJECTS.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def project_key(title: str) -> str:
    """One form for all spellings: "l&#39;Hippodrome d’El Jadida" -> "hippodrome el jadida", "RR n° 320" -> "rr320"."""
    key = re.sub(r"[^a-z0-9]+", " ", normalize_name(html.unescape(title or "")).replace("n°", "n "))
    key = " ".join(_SMALL.sub(" ", key).split())
    for pattern, same in _SAME:
        key = re.sub(pattern, same, key)
    return key


def ancestors(pid: str, parent: dict[str, str]) -> list[str]:
    """The projects that contain this one, nearest first."""
    out = []
    while (pid := parent.get(pid, "")) and pid not in out:
        out.append(pid)
    return out


class Matcher:
    def __init__(self, projects: list[dict]):
        self.ids = {p["project_id"] for p in projects}
        self.parent = {p["project_id"]: p["part_of"] for p in projects}
        self.rules = [(p["project_id"], re.compile(p["match"]), re.compile(p["exclude"]) if p["exclude"] else None)
                      for p in projects if p["match"]]
        self.loose = [(p["project_id"], [[re.compile(rf"\b{w}") for w in words.split()] for words in p["near"].split("|")],
                       re.compile(p["exclude"]) if p["exclude"] else None) for p in projects if p["near"]]

    def named(self, text: str) -> dict[str, str]:
        """{project: words of the text that name it}."""
        key = project_key(text)
        return {pid: m[0] for pid, match, exclude in self.rules if (m := match.search(key)) and not (exclude and exclude.search(key))}

    def near(self, text: str) -> dict[str, str]:
        """{project: loose words found}. `near` is sets of word beginnings; all those of one set must be there, in any order."""
        key, out = project_key(text), {}
        for pid, sets, exclude in self.loose:
            for words in sets:
                if all(found := [w.search(key) for w in words]) and not (exclude and exclude.search(key)):
                    out[pid] = " + ".join(f[0] for f in found)
                    break
        return out

    def precise(self, found: dict[str, str]) -> dict[str, str]:
        """Without the projects that contain another one found."""
        above = {a for pid in found for a in ancestors(pid, self.parent)}
        return {pid: words for pid, words in found.items() if pid not in above}

    def related(self, pids) -> bool:
        """All in one project, or parts of the same one."""
        return len({(ancestors(p, self.parent) or [p])[-1] for p in pids}) <= 1


def _decisions(ids: set[str], items: set[tuple[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    out = defaultdict(dict)
    with DECISIONS.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            item = (r["kind"], r["item_key"])
            if r["decision"] not in ("same", "different", "none"):
                raise ValueError(f"project_link_decisions.csv: unknown decision {r['decision']!r} for {r['item_key']}")
            if (r["decision"] == "none") != (not r["project_id"]):
                raise ValueError(f"project_link_decisions.csv: only 'none' goes without a project: {r['item_key']}")
            if r["project_id"] and r["project_id"] not in ids:
                raise ValueError(f"project_link_decisions.csv: unknown project {r['project_id']!r} for {r['item_key']}")
            if item not in items:
                raise ValueError(f"project_link_decisions.csv: no {r['kind']} {r['item_key']} in silver")
            out[item][r["project_id"]] = r["decision"]
    for item, c in out.items():
        if "none" in c.values() and "same" in c.values():
            raise ValueError(f"project_link_decisions.csv: {item[1]} is marked both none and same")
    return out


def link_rows(projects: list[dict], tenders: list[tuple], open_notices: list[tuple], planned: list[tuple], checks: list[tuple],
              plan_links: list[tuple], review: dict[str, list], judged: dict[tuple[str, str], dict[str, tuple]] | None = None,
              unlinked: dict[tuple[str, str], str] | None = None) -> list[tuple]:
    """silver.project_links rows: (kind, item_key, project_id, outcome, how, evidence). Input rows as in the silver tables.
    `judged` (judgements()) only adds to the review list. `unlinked` is filled with the tenders the LLM may be asked about."""
    m = Matcher(projects)
    in_plan = {p[2] for p in plan_links}
    lines = [p for p in planned if p[0] in in_plan or (p[5] is None and p[27] is None and p[6] in ("travaux", None))]
    title = {("award", t[0]): t[3] for t in tenders} | {("open", o[0]): o[3] for o in open_notices} | {("planned", p[0]): p[3] for p in lines}
    column = {("planned", p[0]): p[4] for p in lines if p[4]}
    buyer = {("award", t[0]): t[1] for t in tenders} | {("open", o[0]): o[1] for o in open_notices} | {("planned", p[0]): p[2] for p in lines}
    decided = _decisions(m.ids, set(title))
    refused = {item: m.ids if "" in c else {p for p, d in c.items() if d == "different"} for item, c in decided.items()}
    show = lambda item: f"{item[0]} {item[1]} {' // '.join(filter(None, (column.get(item), title[item])))[:150]}"  # noqa: E731

    links: dict[tuple[str, str], dict[str, tuple]] = {}
    unclear = set()                              # items whose projects contradict each other: never filled by weaker evidence

    def add(item: tuple[str, str], found: dict[str, str], outcome: str, how: str) -> None:
        found = m.precise({p: w for p, w in found.items() if p not in refused.get(item, ())})
        if not found:
            return
        if not m.related(found):
            unclear.add(item)
            review["titles naming unrelated projects"].append(ToDecide(*item, found, f"{show(item)}\n      = {', '.join(found)}"))
            return
        links[item] = {p: (outcome, how, words) for p, words in found.items()}

    for item, text in title.items():
        if same := {p: "decision" for p, d in decided.get(item, {}).items() if d == "same"}:
            links[item] = {p: ("clear", "read by hand", w) for p, w in m.precise(same).items()}
        elif "" in decided.get(item, {}):
            # a project added after the decision, unless it was ruled out by name
            if found := m.named(text).keys() - decided[item].keys():
                review["marked none, but the title names a project"].append(f"{show(item)}\n      ? {', '.join(found)}")
        else:
            add(item, m.named(text), "clear", "title")

    # --- the notice and its planned contract ---
    outcome_of = {(c[0], c[1]): c[3] for c in checks}
    taken: dict[tuple[str, str], list] = defaultdict(list)
    doubtful = []
    for kind, key, planned_id in plan_links:
        notice, line = (kind, key), ("planned", planned_id)
        a, b = links.get(notice), links.get(line)
        if a and b:
            if not m.related([*a, *b]):
                review["plan links between different projects"].append(f"{show(notice)}\n      = {', '.join(a)}\n      {show(line)}\n      = {', '.join(b)}")
        elif a or b:
            to, found, other = (line, a, notice) if a else (notice, b, line)
            if outcome_of[notice] == "clear":
                taken[to].append((other[1], found))
            elif not set(found) & refused.get(to, set()):
                doubtful.append((to, ToDecide(*to, {p: f"uncertain plan link, from {show(other)}" for p in found},
                                              f"{show(to)}\n      ? {', '.join(found)}, from {show(other)}")))
    for item, sources in taken.items():
        if item not in unclear:
            add(item, {p: key for key, found in sources for p in found}, "likely", "plan link")

    # --- the project column of the plan ---
    for item, text in column.items():
        if item not in links and item not in unclear:
            # `exclude` reads the whole line: it says which works do not belong to the project named in the column
            whole = m.named(f"{text} {title[item]}")
            add(item, {p: w for p, w in m.named(text).items() if p in whole}, "likely", "plan project")

    review["projects through a likely plan link"] += [text for item, text in doubtful if item not in links]
    # Plan lines for works elsewhere in the country are not worth a person's time.
    nearby = title.keys() - {("planned", p[0]) for p in lines if p[22] in ("national", "outside_region")}
    listed = set()
    for item, text in title.items():
        if item in nearby and item not in links and item not in unclear:
            asked = " // ".join(filter(None, (column.get(item), text)))
            if unlinked is not None:
                unlinked[item] = asked
            says = (judged or {}).get((buyer[item], asked), {})
            found = {p: f'{LLM_SAYS}"{quote}"' for p, (answer, quote) in says.items() if answer == "same" and p in m.ids}
            for p, words in m.near(f"{column.get(item, '')} {text}").items():
                found[p] = f"{words}; {found[p]}" if p in found else words
            if found := m.precise({p: w for p, w in found.items() if p not in refused.get(item, ())}):
                listed.add(item)
                review[TO_DECIDE].append(ToDecide(*item, found, f"{show(item)}\n      ? " + ", ".join(f"{p} ({w})" for p, w in found.items())))
    _misspelled({i: t for i, t in title.items() if i in nearby - listed}, projects, links, refused, show, review)
    return [(*item, pid, *link) for item, found in links.items() for pid, link in found.items()]


def _misspelled(title: dict, projects: list[dict], links: dict, refused: dict, show, review: dict[str, list]) -> None:
    """Titles without a project with a word almost like a rare word of one: a typing or scanning error."""
    find = lambda text: set(re.findall(r"[a-z]{6,}", text))  # noqa: E731
    stem = lambda word: re.sub(r"e?s?$", "", word)  # noqa: E731
    words = {item: find(project_key(text)) for item, text in title.items()}
    count = Counter(w for ws in words.values() for w in ws)
    of_project = defaultdict(set)               # word -> projects; a word of two projects tells neither
    for p in projects:
        for w in find(re.sub(r"\\b|[^a-z0-9]", " ", p["match"])):
            of_project[w].add(p["project_id"])
    rare = {w: next(iter(pids)) for w, pids in of_project.items() if len(pids) == 1 and count[w] <= RARE}
    for item, ws in words.items():
        if item in links:
            continue
        found = set()
        for w in ws - of_project.keys():
            if count[w] <= 3:
                near = [r for r in rare if r[0] == w[0] and stem(r) != stem(w)]
                found |= {(rare[r], f"{w} ~ {r}") for r in difflib.get_close_matches(w, near, 1, ALIKE)}
        if found := sorted(f for f in found if f[0] not in refused.get(item, ())):
            review[TO_DECIDE].append(ToDecide(*item, dict(found), f"{show(item)}\n      ? " + ", ".join(f"{pid} ({w})" for pid, w in found)))


def _big_without_project(tenders: list[tuple], lots: list[tuple], open_notices: list[tuple], links: list[tuple], review: dict[str, list]) -> None:
    """Awards and open notices of BIG MAD or more with neither a project nor the decision "none", largest first."""
    amount = Counter()
    for lot in lots:
        amount["award", lot[0]] += lot[4] or 0
    title = {("award", t[0]): t[3] for t in tenders}
    for o in open_notices:
        if not o[16]:                           # with a result, the award is the one to decide
            title["open", o[0]], amount["open", o[0]] = o[3], o[9] or 0
    with DECISIONS.open(encoding="utf-8") as f:
        settled = {(r["kind"], r["item_key"]) for r in csv.DictReader(f) if r["decision"] == "none"} | {link[:2] for link in links}
    review["20M MAD or more without a project"] += [
        f"{kind} {key} {amount[kind, key] / 1_000_000:,.1f} M MAD  {title[kind, key][:150]}"
        for kind, key in sorted(title, key=lambda i: -amount[i]) if amount[kind, key] >= BIG and (kind, key) not in settled]


def match_rows(out: dict[str, list], review: dict[str, list], judged: dict[tuple[str, str], dict[str, tuple]]) -> None:
    projects = read_projects()
    # parents first, for the foreign key
    order = sorted(projects, key=lambda p: len(ancestors(p["project_id"], {q["project_id"]: q["part_of"] for q in projects})))
    out["projects"] = [(p["project_id"], p["name"], p["part_of"] or None, p["sector"], p["code"] or None, p["owner"] or None,
                        p["status"] or "unknown", int(p["budget_mad"]) if p["budget_mad"] else None, p["confidence"] or None, p["source"],
                        p["checked_on"], p["note"] or None) for p in order]
    out["project_links"] = link_rows(projects, out["tenders"], out["open_notices"], out["planned_contracts"], out["plan_checks"],
                                     out["plan_links"], review, judged)
    _big_without_project(out["tenders"], out["lots"], out["open_notices"], out["project_links"], review)


def judgements(conn) -> dict[tuple[str, str], dict[str, tuple]]:
    """{(buyer_id, title as asked): {project: (answer, quote)}}, the newest answer of the current prompt. Empty while JUDGE_ON_LIST is off."""
    if not JUDGE_ON_LIST:
        return {}
    out = defaultdict(dict)
    for buyer_id, title, pid, answer, quote in conn.execute(
            """SELECT buyer_id, title, project_id, answer, quote FROM tender_project_judgements WHERE prompt_version = %s
               ORDER BY created_at""", (JUDGE_PROMPT,)):
        out[buyer_id, title][pid] = (answer, quote)
    return out


def stored_rows(conn, review: dict[str, list], unlinked: dict[tuple[str, str], str] | None = None) -> list[tuple]:
    """The links that today's CSVs give on the stored silver tables, without a rebuild."""
    rows = [conn.execute(f"SELECT * FROM silver.{t}").fetchall()
            for t in ("tenders", "open_notices", "planned_contracts", "plan_checks", "plan_links")]
    links = link_rows(read_projects(), *rows, review, judgements(conn), unlinked)
    _big_without_project(rows[0], conn.execute("SELECT * FROM silver.lots").fetchall(), rows[1], links, review)
    return links


# --- report --------------------------------------------------------------------------------

def report(conn) -> None:
    q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    print("\n=== Major projects ===")
    print(f"  {'':22}{'awards':>8}{'open':>8}{'planned':>9}")
    for how, outcome, *n in q("""SELECT how, outcome, count(*) FILTER (WHERE kind = 'award'), count(*) FILTER (WHERE kind = 'open'),
                                 count(*) FILTER (WHERE kind = 'planned') FROM silver.project_links GROUP BY 1, 2 ORDER BY 2, 3 DESC"""):
        print(f"  {how + ' (' + outcome + ')':22}{n[0]:8}{n[1]:8}{n[2]:9}")
    # A project's tenders are its own and those of its parts, each counted once.
    rows = q("""WITH RECURSIVE up AS (SELECT project_id, project_id AS whole FROM silver.projects
                    UNION SELECT up.project_id, p.part_of FROM up JOIN silver.projects p ON p.project_id = up.whole WHERE p.part_of IS NOT NULL),
                mine AS (SELECT DISTINCT whole, kind, item_key FROM up JOIN silver.project_links USING (project_id))
                SELECT p.project_id, count(m.item_key) FILTER (WHERE kind = 'award'), count(m.item_key) FILTER (WHERE kind = 'open'),
                       count(m.item_key) FILTER (WHERE kind = 'planned'),
                       coalesce(sum((SELECT sum(amount_mad) FROM silver.lots l WHERE m.kind = 'award' AND l.tender_id = m.item_key
                                     AND l.outcome = 'awarded')), 0)
                FROM silver.projects p LEFT JOIN mine m ON m.whole = p.project_id GROUP BY 1 ORDER BY 5 DESC, 1""")
    print(f"\n  {'project (with its parts)':30}{'awards':>8}{'open':>8}{'planned':>9}{'awarded M MAD':>15}")
    for pid, a, o, p, amount in rows:
        if a or o or p:
            print(f"  {pid:30}{a:8}{o:8}{p:9}{float(amount) / 1e6:15,.1f}")
    print(f"  no tender: {', '.join(r[0] for r in rows if not (r[1] or r[2] or r[3]))}")
    linked, total = q("""SELECT sum(amount_mad) FILTER (WHERE tender_id IN (SELECT item_key FROM silver.project_links WHERE kind = 'award')),
                         sum(amount_mad) FROM silver.lots WHERE outcome = 'awarded'""")[0]
    print(f"  awarded in a project, each tender once: {float(linked or 0) / 1e6:,.0f} of {float(total or 0) / 1e6:,.0f} M MAD")
