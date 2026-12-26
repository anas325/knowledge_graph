"""Which file replaced which, and what became of each planned contract (a slowly changing dimension, type 2).

A buyer that changes its plan uploads a new file with a new number, and the portal takes the old one off its list. Both
files are kept in bronze. Here every line gets the dates it was in force: valid_to is empty while it still counts. A line
of an older file ends when a newer file repeats it (`updated`, with a link to the newer line), or when the newer file is
the whole plan again and leaves it out (`dropped`). A new file that repeats fewer than half of the old lines only adds or
changes: the lines it does not name stay in force. Rules only, no LLM. Run through silver.build.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher

from tenders.plan_links import _differs, _text, _words

WHOLE = 0.5             # share of the old lines that a file must repeat to count as the whole plan
SAME = 0.6              # share of words in common from which two lines are the same contract

LETTERS = 0.93          # share of letters in common from which the difference is a misprint


@dataclass
class Line:
    id: str
    object: str
    project: str
    place: str
    values: dict                    # what is compared to say what changed
    year: int | None                # year planned for, else the year of the plan
    valid_from: date | None
    words: frozenset[str] = frozenset()
    valid_to: date | None = None
    end_reason: str | None = None
    previous_id: str | None = None
    next_id: str | None = None
    changes: list[str] | None = None

    def __post_init__(self):
        self.words = _words(" ".join((self.object, self.project, self.place)))


@dataclass
class Plan:
    key: str
    buyer_id: str
    year: int
    since: date | None              # published, else first seen by us
    first_seen: datetime | None
    last_seen: datetime | None
    lines: list[Line] = field(default_factory=list)
    version_no: int = 1             # among the versions we hold
    replaces: str | None = None
    replaces_how: str | None = None

    @property
    def order(self) -> tuple:       # a year's own amendments come before the next year's plan
        return self.year, self.since or date.min, int(self.key.partition(":")[2])


def line(contract: tuple, plan_year: int, since: date | None) -> Line:
    """From a row of silver.planned_contracts."""
    c = contract
    return Line(c[0], _text(c[3]), _text(c[4] or ""), _text(c[24] or ""),
                {"object": re.sub(r"\W", "", _text(c[3])), "category": c[6], "year": c[8], "period": (c[10], c[11]), "procedure": c[14],
                 "estimate": c[16] and float(c[16]), "place": c[21]}, c[8] or plan_year, since)


def _misprint(a: Line, b: Line) -> bool:
    """Almost the same letters and exactly the same numbers."""
    if abs(len(a.object) - len(b.object)) > 4 or re.findall(r"\d+", a.object) != re.findall(r"\d+", b.object) or a.place != b.place:
        return False
    m = SequenceMatcher(None, a.object, b.object, autojunk=False)
    return m.real_quick_ratio() >= LETTERS and m.quick_ratio() >= LETTERS and m.ratio() >= LETTERS


def _pairs(old: list[Line], new: list[Line]) -> list[tuple[Line, Line]]:
    """The lines that are the same contract, each used once: the same words first, then likely misprints and rewordings."""
    out, old, new = [], list(old), list(new)
    for key in (lambda x: (x.object, x.project, x.place, x.year, x.values["estimate"]),
                lambda x: (x.object, x.project, x.place, x.year), lambda x: (x.object, x.project, x.place)):
        waiting = defaultdict(list)
        for o in old:
            if o.object:
                waiting[key(o)].append(o)
        for n in new:
            if waiting[key(n)]:
                out.append((waiting[key(n)].pop(0), n))
        used = {x.id for pair in out for x in pair}
        old, new = ([x for x in xs if x.id not in used] for xs in (old, new))
    near = []
    for o in old:
        for n in new:
            shared = len(o.words & n.words)
            if o.object and _misprint(o, n):
                near.append((-1, o.year != n.year, o.id, n.id, o, n))
            elif shared and (score := shared / len(o.words | n.words)) >= SAME and not (
                    _differs(o.object, n.object) or _differs(n.object, o.object) or (o.place and n.place and not _words(o.place) & _words(n.place))):
                near.append((-score, o.year != n.year, o.id, n.id, o, n))
    used = set()
    for *_, o, n in sorted(near, key=lambda x: x[:4]):
        if not {o.id, n.id} & used:
            used |= {o.id, n.id}
            out.append((o, n))
    return out


def link(plans: list[Plan]) -> list[str]:
    """Sets the dates and links of every plan and line; returns one sentence per replacement, for review."""
    notes, buyers = [], defaultdict(list)
    for p in sorted(plans, key=lambda p: p.order):
        gone = [q for q in buyers[p.buyer_id] if q.year == p.year and q.last_seen and p.first_seen and q.last_seen < p.first_seen]
        older = [q for q in buyers[p.buyer_id] if q.year < p.year]
        buyers[p.buyer_id].append(p)
        if gone:
            p.replaces, p.version_no = gone[-1].key, gone[-1].version_no + 1
        # Next year's plan covers the later years of this year's plan, which stays on the portal.
        for kind, before in (("replaces", [x for q in gone for x in q.lines]),
                             ("takes over the later years of", [x for q in older for x in q.lines if x.year >= p.year])):
            before = [x for x in before if not x.valid_to]
            if not before:
                continue
            pairs = _pairs(before, [x for x in p.lines if not x.previous_id])
            for o, n in pairs:
                o.valid_to, o.end_reason, o.next_id = max(filter(None, (p.since, o.valid_from)), default=None), "updated", n.id
                n.previous_id, n.changes = o.id, [k for k, v in o.values.items() if v != n.values[k]]
            whole = len(pairs) >= WHOLE * len(before)
            left = [x for x in before if not x.valid_to]
            if whole:
                for o in left:
                    o.valid_to, o.end_reason = max(filter(None, (p.since, o.valid_from)), default=None), "dropped"
            if gone and kind == "replaces":
                p.replaces_how = "whole" if whole else "changes"
            notes.append(f"{p.key} ({p.since}) {kind} {', '.join(q.key for q in (gone if kind == 'replaces' else older))}: "
                         f"{'whole plan' if whole else 'only changes'}; {len(pairs)} of {len(before)} lines repeated, "
                         f"{len(left)} {'dropped' if whole else 'kept'}, {sum(not x.previous_id for x in p.lines)} new")
    return notes


def newest(plans: list[Plan]) -> dict[str, str]:
    """Line id -> id of the same contract in the newest file that names it, for the lines that were updated."""
    after = {x.id: x.next_id for p in plans for x in p.lines if x.next_id}
    out = {}
    for i in after:
        end = after[i]
        while end in after:
            end = after[end]
        out[i] = end
    return out
