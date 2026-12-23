"""
Turn the tables of buyers' plans (tender_plan_tables) into one row per planned contract
(tender_plan_items). Rules only, no LLM: every value is text copied from a cell, plus its reading.

- Columns are recognised by their French or Arabic title. A table without titles continues the previous one
  when it has as many columns; failing that, its columns are recognised by what they contain
  (amounts, months, procedures; the longest text is the object).
- The budget year and the category (travaux, fournitures, services) come from the headings above the table.
- An estimate or a period that cannot be read without doubt keeps its text and gets no value.
- In an amendment, the lines under "au lieu de" (the old wording) are left out.
- Columns naming a contact person are never read.

Usage:
    cd Pipelines
    uv run python -m tenders.plan_items             # all files read by tenders.plan_tables
    uv run python -m tenders.plan_items --report
"""

import argparse
import os
import re
from collections import Counter
from dataclasses import astuple, dataclass, fields
from datetime import date

from dotenv import load_dotenv

load_dotenv()

from common.names import normalize_name
from db import pg
from tenders.plan_places import plan_place
from tenders.plan_tables import VERSION as TABLES_VERSION
from tenders.upcoming import _cfg

VERSION = "plan-items-v2"     # bump when the rules change; results are kept per version

# First match wins. Keys are compared after normalize_name (no accents, no hamza).
_COLUMNS = [(name, re.compile(rx)) for name, rx in [
    ("skip", r"coordonnees|responsable|service concerne|مراجع المصلحه?|المصلح|التنسيق|\btva\b|compte|date reelle|quantit"),
    ("number", r"^n ?[°ºo]?\.?$|^numero|^رقم$|^الرقم$|^العدد$|^ر\.?ت$"),
    ("reserved", r"pme|reserve|مقاول|مخصص"),
    ("period", r"\bmois\b|periode|\bdate\b|trimestre|echeance|الفتر|فتر[ةه]|شهر|تاريخ"),
    ("estimate", r"estimation|montant|\bcout\b|تقدير|كلف[ةه]"),
    ("procedure", r"\bmode\b|passation|طريق[ةه]|طرق|ابرام"),
    ("object", r"ob[ij]et|designation|موضوع|\bmarches?$|^الاشغال$"),
    ("project", r"intitule|\bprojets?\b|عنوان"),
    ("place", r"\blieux?\b|localisation|مكان|^direction$"),
    ("nature", r"\bnature|طبيع|نوع|\btype\b"),
    ("note", r"observation|ملاحظ|مالحظ"),
]]
_CATEGORY = [("travaux", re.compile(r"\btravaux\b|اشغال|الشغال")),
             ("fournitures", re.compile(r"\bfournitures?\b|توريد")),
             ("services", re.compile(r"\bservices?\b|\betudes\b|خدمات"))]
_YEAR_HEADING = re.compile(r"annee|exercice|budgetaire|سن[ةه]")
_CONTACT = re.compile(r"@|\b(t[eé]l|gsm|e?-?mail)\b|\b0[5-8]([ .-]?\d{2}){4}\b", re.I)     # staff names, phones and emails are never kept
_NOTHING = re.compile(r"^(neant|rien|لا شي|ﻻ شي|total|sous.total|المجموع|[-_./ x0]*$)")

_MONTHS = [r"janv|يناير", r"fevr|فبراير", r"\bmars\b|مارس", r"\bapril|avril|\bavr\b|ابريل|أبريل", r"\bmai\b|ماي", r"\bjuin\b|يوني",
           r"juil|يوليو", r"\ba?out\b|غشت", r"\bsept|شتنبر", r"\b[o0]ct|اكتوبر", r"\bnov|نونبر", r"\bdec|دجنبر"]
_ORDINAL = [r"\b1 ?(?:er|ere|e)?\b|premier|\bi\b|اول", r"\b2 ?(?:e|eme|nd|nde)?\b|deuxieme|second|\bii\b|ثاني",
            r"\b3 ?(?:e|eme)?\b|troisieme|\biii\b|ثالث", r"\b4 ?(?:e|eme)?\b|quatrieme|\biv\b|رابع"]


@dataclass
class Item:
    member: str
    page: int
    budget_year: int | None
    category: str | None        # travaux | fournitures | services
    section: str | None         # project the contract belongs to: its own column, or a sub-heading row
    object: str
    nature: str | None
    place: str | None
    procedure: str | None
    estimate_text: str | None
    estimate: float | None      # MAD; None when absent or doubtful
    estimate_label: str | None  # column title: may say HT or TTC
    period_text: str | None
    month_from: str | None      # YYYY-MM
    month_to: str | None
    period_label: str | None    # column title: publication, launch or bid-opening month
    reserved_text: str | None
    engine: str


def column(title: str) -> str | None:
    key = normalize_name(title)
    return next((name for name, rx in _COLUMNS if rx.search(key)), None) if len(key) < 140 else None


_NUMBER = re.compile(r"\d{1,5}(?:[ .,\u202f]\d{3})+(?!\d)(?:\s?[.,]\s?\d{1,2}(?!\d))?|\d+(?:[.,]\s?\d{1,2}(?!\d))?")


def parse_estimate(text: str, title: str = "") -> float | None:
    """'3 294 638 574,00 DH TTC' -> 3294638574.0; '37 800 Kdhs' -> 37800000.0; several amounts -> None."""
    text = re.sub(r"(\d{3}) 00(?!\d)", r"\1,00", text.replace("،", ","))     # OCR drops the comma: '700 000 00'
    found = _NUMBER.findall(text)
    if len(found) != 1:
        return None
    number, unit = found[0].strip(), normalize_name(f"{text} {title}")
    scale = 1e3 if re.search(r"\bk ?\.?dhs?\b|\bkdh|milliers? de d", unit) else \
        1e6 if re.search(r"\bm ?\.?dhs?\b|\bmdhs?\b|millions?", unit) else 1
    decimals = r"\d{1,3}" if scale == 1e6 else r"\d{1,2}"            # '160,000' in MDH is 160 million
    if re.fullmatch(r"\d{1,3}(?: \d{3})+[.,]\d{3}", number):        # '850 000.000': spaces, then three decimals
        decimals = r"\d{1,3}"
    m = re.fullmatch(rf"(.*?)(?:[.,]\s?({decimals}))?", number)
    value = float(re.sub(r"\D", "", m[1]) + "." + (m[2] or "0")) * scale
    return value if value >= 1000 else None     # below: a misread cell or an unstated unit


def parse_period(text: str, year: int | None) -> tuple[str | None, str | None]:
    """'Avril-Mai 2026' -> ('2026-04', '2026-05'); '1er semestre' + 2026 -> ('2026-01', '2026-06')."""
    key = normalize_name(text.replace("_", " "))
    if m := re.fullmatch(r"(?:\d{1,2}/)?(\d{1,2})/(20\d\d)", key):
        return (f"{m[2]}-{int(m[1]):02}",) * 2 if 1 <= int(m[1]) <= 12 else (None, None)
    if m := re.fullmatch(r"du \d{1,2}/(\d{2})/(20\d\d) au \d{1,2}/(\d{2})/(20\d\d)", key):
        return f"{m[2]}-{m[1]}", f"{m[4]}-{m[3]}"
    if m := re.fullmatch(r"(?:annee |خلال |خالل |من |برسم |سن[ةه] )*(20[23]\d)", key):
        return f"{m[1]}-01", f"{m[1]}-12"
    if year and re.search(r"السن[ةه] الجار|annee en cours$", key) and not re.search(r"trim|sem", key):
        return f"{year}-01", f"{year}-12"
    key = re.sub(r"(?<=[^\W\d_])(?=20[23]\d)", " ", key)      # Mai2026
    key = re.sub(r"\bt ?([1-4])\b", r"\1 trim", re.sub(r"\bz(?=eme)", "2", re.sub(r"\b[li](?=ere?\b)", "1", key)))     # T2; OCR: Zéme
    years = set(re.findall(r"20[23]\d", key))
    if len(years) > 1:
        return None, None
    year = int(years.pop()) if years else (2000 + int(m[1]) if (m := re.search(r"\.?-(2\d)$", key)) else year)
    if not year:
        return None, None
    months = [i for i, rx in enumerate(_MONTHS, 1) if re.search(rx, key)]
    if not months:
        rest = re.sub(r"20[23]\d", " ", key)
        size = 3 if re.search(r"trim|فصل|ربع|الثلا\S* اشهر", rest) else 6 if re.search(r"sem|نصف|اسدس|ست[ةه] اشهر", rest) else 0
        rest = re.sub(r"trim\w*|sem\w*|الثلا\S* اشهر", " ", re.sub(r"(?<=\d)(?=trim|sem)", " ", rest))
        nth = [i for i, rx in enumerate(_ORDINAL, 1) if re.search(rx, rest)]
        if not size or not nth or max(nth) * size > 12:
            return None, None
        months = [(min(nth) - 1) * size + 1, max(nth) * size]
    return f"{year}-{min(months):02}", f"{year}-{max(months):02}"


_PROCEDURE = re.compile(r"appel|\ba\.?o\b|\ba\.?o\.?[ons]|\bb\.?c\b|bon de com|concours|consultation|convention|طلب|سند|عرض|صفق")


_LOOKS_LIKE = {
    "estimate": lambda t: parse_estimate(t) and re.search(r"\d[ .,]?\d{3}", t) and len(re.sub(r"[\d .,]", "", t)) < 8,
    "period": lambda t: len(t) < 40 and parse_period(t, 2026)[0],
    "procedure": lambda t: len(t) < 60 and _PROCEDURE.search(normalize_name(t)),
}


def _share(rows: list[list], i: int, field: str) -> float:
    """Share of the filled cells of column i that look like the field."""
    cells = [r[i] for r in rows if i < len(r) and r[i]]
    return sum(bool(_LOOKS_LIKE[field](t)) for t in cells) / len(cells) if cells else 0


def _guess(rows: list[list]) -> list[str | None] | None:
    """Columns recognised by their content; None unless the object and an amount, month or procedure stand out."""
    width, columns = len(rows[0]), {}
    cells = [[r[i] for r in rows if i < len(r) and r[i]] for i in range(width)]
    for name in _LOOKS_LIKE:
        share, i = max((_share(rows, i, name) if i not in columns else 0, i) for i in range(width))
        if share > 0.5:
            columns[i] = name
    left = {i: sum(map(len, c)) / len(rows) for i, c in enumerate(cells) if i not in columns}
    longest = max(left, key=left.get, default=None)
    if not columns or longest is None or left[longest] < 15:
        return None
    return [columns.get(i, "object" if i == longest else None) for i in range(width)]


class _Reader:
    """Reads one file's pages in order, carrying the headings and the column titles along."""

    def __init__(self, plan_year: int):
        self.plan_year = plan_year
        self.year: int | None = plan_year
        self.category: str | None = None
        self.last = ""              # last heading seen: year | category, '' after a table
        self.year_first = False
        self.guessed = False        # the columns come from _guess, not from titles
        self.replaced = False       # inside the 'au lieu de' (old) half of an amendment
        self.columns: list[str | None] = []
        self.titles: list[str] = []
        self.items: list[Item] = []
        self.tables = self.unread = 0

    def heading(self, text: str) -> None:
        for line in text.split("\n"):
            key = normalize_name(line)
            if re.search(r"\bau lieu de\b", key):
                self.replaced = True
            elif re.search(r"\bdevient\b|\blire\b", key):
                self.replaced = False
            kinds = [c for c, rx in _CATEGORY if rx.search(key)]
            if len(kinds) == 1 and len(key) < 70 and not re.search(r"\b(direction|division|secteur|bureau)\b", key):
                # Some plans put the categories under each year, others the years under each category.
                if self.last == "year":
                    self.year_first = True
                elif kinds[0] != self.category and not self.year_first:
                    self.year = self.plan_year
                self.category, self.last = kinds[0], "category"
            years = sorted({int(y) for y in re.findall(r"20[23]\d", key)})
            years = [y for y in years if y >= self.plan_year - 1]
            if years and _YEAR_HEADING.search(key):
                if self.last == "category" and not kinds:
                    self.year_first = False
                # The opening sentence ("... pour l'annee 2026 et les deux annees suivantes") sets no order.
                self.year, self.last = years[0], "year" if len(years) == 1 and len(key) < 60 else ""
            elif re.search(r"deux annees suivantes|السنتين", key) and "agrege" in key + "مجمع مجتمع" * ("السنتين" in key):
                self.year = None        # the heading for each of the two years normally follows

    def _header(self, rows: list[list], first: int = 0, search: int = 15) -> int:
        """Index of the first row after the column titles, 0 if none is found in the rows searched."""
        for i, row in enumerate(rows[first:first + search], first):
            cols = [column(c) if c else None for c in row]
            named = {c for c in cols if c and c != "skip"}
            if len(named) < 2 or not named & {"object", "project", "nature"} or len(named - {"number"}) < 2:
                continue
            for above in rows[first:i]:
                self.heading(" ".join(c for c in above if c))
            titles = [c or "" for c in row]
            i += 1
            # Titles running over several rows: the next rows hold only title fragments.
            while i < len(rows) and "object" in cols and not rows[i][cols.index("object")] and not any(
                    re.search(r"\d", c or "") for c in rows[i]) and any(rows[i]):
                titles = [f"{t} {c or ''}".strip() for t, c in zip(titles, rows[i])]
                i += 1
            self.columns, self.titles = [column(t) if t else None for t in titles], titles
            return i
        return 0

    def table(self, rows: list[list], member: str, page: int, engine: str) -> None:
        width = len(rows[0])
        if width < 3:       # letterheads and signature boxes
            for row in rows:
                self.heading(" ".join(c for c in row if c))
            return
        self.tables += 1
        start = self._header(rows)
        continued = not start
        titled = [i for i, t in enumerate(self.titles) if t]
        if start:
            self.guessed = False
        elif self.guessed and (guess := _guess(rows)) and sum(map(bool, guess)) >= sum(map(bool, self.columns)):
            self.columns, self.titles = guess, [c or "" for c in guess]
        elif width == len(self.columns):
            pass
        elif width == len(titled):      # the same table on a new page, without its merged columns
            self.columns, self.titles = [self.columns[i] for i in titled], [self.titles[i] for i in titled]
        elif width == 3 and all(re.fullmatch(r"\W*\d{0,3}\W*", r[0] or "") for r in rows):
            self.columns, self.titles = ["number", "object", "place"], ["N°", "Objet", "Lieu"]    # decree's model for years 2 and 3
        elif guess := _guess(rows):
            self.columns, self.titles, self.guessed = guess, [c or "" for c in guess], True
        else:
            self.unread += 1
            for row in rows:
                self.heading(" ".join(c for c in row if c))
            return
        at, spans = self._places(width, engine, rows[start:])
        self.last = ""
        section, above = None, {}
        skip_to = 0
        for n, row in enumerate(rows[start:], start):
            if n < skip_to:
                continue
            filled = [c for c in row if c]
            if not filled:
                continue
            if n > start and (skip_to := self._header(rows, n, 1)):      # titles again: another year or category
                at, spans = self._places(width, engine, rows[n + 1:])
                section, above = None, {}
                continue
            if len(filled) == 1 and continued and self.items and n == 0:
                where = next(i for i, c in enumerate(row) if c)     # end of a row cut by the page break
                for name in ("object", "place"):
                    if at.get(name) == where:
                        last = self.items[-1]
                        setattr(last, name, f"{getattr(last, name) or ''} {filled[0]}".strip())
                if where in (at.get("object"), at.get("place")):
                    continue
            if len(filled) == 1:
                i = next(i for i, c in enumerate(row) if c == filled[0])
                if _CONTACT.search(filled[0]) or (i < len(self.columns) and self.columns[i] == "skip"):
                    continue        # the end of a contact cell, cut by the page
                section = None if _NOTHING.match(normalize_name(filled[0])) else filled[0]
                self.heading(filled[0])
                continue
            if len({column(c) for c in filled if len(c) < 40} - {None}) >= 3 and not re.search(r"\d{3}", " ".join(filled)):
                continue        # titles repeated, too damaged to be taken for a header
            values = {}
            for name, i in at.items():
                cell = row[i] if i < len(row) else ""
                if not cell and spans.get(i):
                    cell = next((row[j] for j in spans[i] if j < len(row) and row[j]), cell)
                values[name] = above.get(name, "") if cell is None else cell     # merged with the row above
            # Some buyers type the values under the wrong title.
            for a, b, reads in (("estimate", "place", parse_estimate), ("period", "procedure", lambda t: parse_period(t, 2026)[0])):
                if values.get(a) and values.get(b) and not reads(values[a]) and reads(values[b]) \
                        and (a != "estimate" or re.fullmatch(r"[\d .,]+(dhs?|mad|ttc|ht|k| )*", values[b].lower())):
                    values[a], values[b] = values[b], values[a]
            above = values
            obj = values.get("object", "")
            if len(obj) < 4 or _NOTHING.match(normalize_name(obj)) or not re.search(r"[^\W\d_]{3}", obj):
                continue
            if self.replaced:
                continue
            for name in ("project", "nature", "place", "procedure"):
                if _CONTACT.search(values.get(name) or ""):
                    values[name] = ""
            nature = values.get("nature") or None
            own = [c for c, rx in _CATEGORY if rx.search(normalize_name(nature or ""))]
            period, estimate = values.get("period") or None, values.get("estimate") or None
            self.items.append(Item(
                member, page, self.year, own[0] if len(own) == 1 else self.category,
                values.get("project") or section, obj, nature,
                values.get("place") or None, values.get("procedure") or None,
                estimate, parse_estimate(estimate, self.titles[at["estimate"]]) if estimate else None,
                self.titles[at["estimate"]] or None if estimate else None,
                period, *(parse_period(period, self.year) if period else (None, None)),
                self.titles[at["period"]] or None if period else None,
                values.get("reserved") or None, engine))

    def _places(self, width: int, engine: str, body: list[list]) -> tuple[dict[str, int], dict[int, list[int]]]:
        """Column number of each field, and the untitled columns that belong to it."""
        at: dict[str, int] = {}
        for i, c in enumerate(self.columns):
            if c and (c not in at or (c == "estimate" and "ttc" in self.titles[i].lower())):
                at[c] = i
        # A title over merged columns: the value may sit in any of them.
        spans = {i: [j for j in range(i + 1, width) if all(not self.titles[k] for k in range(i + 1, j + 1))]
                 for i in at.values()} if engine != "openpyxl" else {}
        for other in ("project", "nature"):
            if "object" not in at and other in at:
                at["object"] = at.pop(other)
        # Titles that OCR merged or misread: trust the content when it clearly says another column.
        for field in _LOOKS_LIKE:
            if field in at and _share(body, at[field], field) < 0.3:
                share, i = max((_share(body, i, field), i) for i in range(width) if i not in at.values() or i == at.get("place"))\
                    if len(set(at.values())) < width or "place" in at else (0, 0)
                if share > 0.7:
                    old, at[field] = at[field], i
                    spans.pop(old, None)
                    if at.get("place") in (None, i) and any(r[old] for r in body if old < len(r)):
                        at["place"] = old
        return at, spans


def read_items(pages: list[tuple[str, int, str, list[dict]]], plan_year: int) -> _Reader:
    """pages: (member, page, engine, blocks) of one plan, in order."""
    total = None
    for member in dict.fromkeys(p[0] for p in pages):
        reader = _Reader(plan_year)
        for _, page, engine, blocks in (p for p in pages if p[0] == member):
            for block in blocks:
                if "text" in block:
                    reader.heading(block["text"])
                elif block["table"]:
                    reader.table(block["table"], member, page, engine)
        if total is None:
            total = reader
        else:
            total.items += reader.items
            total.tables += reader.tables
            total.unread += reader.unread
    if total:
        total.items = _without_copies(total.items)
    return total


def _without_copies(items: list[Item]) -> list[Item]:
    """A zip can hold the same plan twice (Word and its scan, French and Arabic): keep the most reliable copy.

    Same amounts are not enough: a plan split into one file per category repeats round amounts, so
    a copy must also hold no category that the kept file lacks.
    """
    by_member: dict[str, list[Item]] = {}
    for item in items:
        by_member.setdefault(item.member, []).append(item)
    kept: list[str] = []
    seen: list[tuple[Counter, set]] = []
    for member in sorted(by_member, key=lambda m: by_member[m][0].engine == "tesseract"):
        amounts = Counter(i.estimate for i in by_member[member] if i.estimate)
        categories = {i.category for i in by_member[member]} - {None}
        if amounts.total() >= 3 and any((amounts & a).total() >= 0.6 * amounts.total() and categories <= c
                                        for a, c in seen):
            continue
        kept.append(member)
        seen.append((amounts, categories))
    return [i for i in items if i.member in kept]


def _plans(conn, only_new: bool):
    rows = conn.execute(
        """SELECT t.org_acronyme, t.plan_id, p.year, t.member, t.page, t.engine, t.blocks
           FROM tender_plan_tables t JOIN tender_plans_raw p USING (org_acronyme, plan_id)
           WHERE t.version = %s AND NOT (%s AND EXISTS (SELECT 1 FROM tender_plan_items i
                 WHERE (i.org_acronyme, i.plan_id, i.version) = (t.org_acronyme, t.plan_id, %s)))
           ORDER BY 1, 2, 4, 5""", (TABLES_VERSION, only_new, VERSION)).fetchall()
    plans: dict = {}
    for org, plan_id, year, *page in rows:
        plans.setdefault((org, plan_id, year), []).append(tuple(page))
    return plans


def main() -> None:
    names = [f.name for f in fields(Item)]
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        plans, count, tables, unread, empty = _plans(conn, True), 0, 0, 0, []
        for (org, plan_id, year), pages in plans.items():
            reader = read_items(pages, year)
            tables, unread = tables + reader.tables, unread + reader.unread
            if not reader.items:
                empty.append(plan_id)
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(
                    f"INSERT INTO tender_plan_items (org_acronyme, plan_id, version, item, {', '.join(names)}) "
                    f"VALUES ({', '.join(['%s'] * (len(names) + 4))}) ON CONFLICT DO NOTHING",
                    [(org, plan_id, VERSION, n, *astuple(i)) for n, i in enumerate(reader.items, 1)])
            count += len(reader.items)
        print(f"{len(plans)} plans, {count} planned contracts; {unread} of {tables} tables not recognised.")
        if empty:
            print(f"No contract read from {len(empty)} plans: {', '.join(empty)}")


def report() -> None:
    national = frozenset(_cfg()["plans"]["extra_buyers"])
    with pg.connect() as conn:
        rows = conn.execute(
            """SELECT i.plan_id, p.buyer, i.budget_year, i.category, i.object, i.section, i.place, i.estimate_text, i.estimate::float,
                      i.period_text, i.month_from, i.month_to
               FROM tender_plan_items i JOIN tender_plans_raw p USING (org_acronyme, plan_id)
               WHERE i.version = %s""", (VERSION,)).fetchall()
    share = lambda n, d: f"{n}/{d} ({100 * n / d:.0f}%)" if d else "0"
    total = lambda rs: f"{len(rs)} contracts, {sum(r[8] or 0 for r in rs) / 1e6:,.0f}M MAD on the {sum(r[8] is not None for r in rs)} with an estimate"
    print(f"{len(rows)} planned contracts from {len({r[0] for r in rows})} plans ({VERSION})")
    print("  by year:    ", dict(Counter(r[2] for r in rows).most_common()))
    print("  by category:", dict(Counter(r[3] for r in rows).most_common()))
    print("  estimate read:", share(sum(r[8] is not None for r in rows), sum(bool(r[7]) for r in rows)), "of those that give one")
    print("  period read:  ", share(sum(r[10] is not None for r in rows), sum(bool(r[9]) for r in rows)), "of those that give one")
    print("  with a place: ", share(sum(bool(r[6]) for r in rows), len(rows)))

    placed = [(r, plan_place(r[1], r[6], r[5], r[4], national)) for r in rows]
    print("  matched to:   ", dict(Counter(m.outcome for _, m in placed).most_common()))
    where = {id(r): m for r, m in placed if m.outcome not in ("national", "outside_region")}
    local = [r for r in rows if id(r) in where]
    works, now = [r for r in local if r[3] == "travaux"], f"{date.today():%Y-%m}"
    print(f"\nCasablanca-Settat: {len(local)} contracts, of which works: {total(works)}")
    print("  works planned up to last month:  ", total([r for r in works if r[11] and r[11] < now]))
    print("  works planned from this month on:", total([r for r in works if r[11] and r[11] >= now]))
    print("  works for later years, no month: ", total([r for r in works if not r[11] and r[2] and r[2] > date.today().year]))
    ahead = [r for r in works if (r[11] and r[11] >= now) or (not r[11] and r[2] and r[2] > date.today().year)]
    for title, kinds in (("commune or arrondissement", ("commune",)), ("province only", ("province_only",)),
                         ("several places or the whole region", ("multi_place", "region"))):
        print(f"  works matched to a {title}:" if kinds != ("multi_place", "region") else f"  works over {title}:",
              total([r for r in works if where[id(r)].outcome in kinds]))
    print("Works still ahead, by place (contracts, M MAD where estimated):")
    by_place = Counter(where[id(r)].name or "several places / region" for r in ahead)
    for name, n in by_place.most_common(20):
        print(f"  {n:4}  {sum(r[8] or 0 for r in ahead if (where[id(r)].name or 'several places / region') == name) / 1e6:7,.1f}M  {name}")
    print("Largest works:")
    for r in sorted((r for r in works if r[8]), key=lambda r: -r[8])[:25]:
        print(f"  {r[8] / 1e6:8,.1f}M  {r[10] or r[2]}  plan {r[0]}  {r[1].partition(' - ')[2][:38]} | {r[4][:95]} | {where[id(r)].name or where[id(r)].outcome}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    report() if ap.parse_args().report else main()
