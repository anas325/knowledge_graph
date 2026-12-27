"""Cleaning rules for one line of a buyer's plan: category, year, months, estimate, procedure, small firms, readability.

Bronze (tender_plan_items) keeps what was read in each cell. The rules here repair what a cell alone cannot show: a
month typed in the amount column, a study listed among the works, a year heading that the line itself contradicts.
Every function returns the value with the rule that gave it, None when the bronze value stands.
"""

import re
from collections import Counter

from common.names import normalize_name
from tenders.plan_items import _NUMBER, parse_estimate, parse_period
from tenders.plan_links import _STOP, _TYPE_WORD
from tenders.plan_places import _flat

CONFIRMED, SINGLE, REJECTED, MISSING = "confirmed", "single_reading", "rejected", "missing"

# --- category ----------------------------------------------------------------------------

_STUDY = re.compile(r"^(?:l |la |les |realisation (?:d |de |des |de l )*|prestations? (?:d |de |des )*|marches? (?:d |de )*)*"
                    r"(?:etudes?|controles?|essais|suivi|assistance|expertises?|gardiennage|topographi\w*|coordination|architecte)\b"
                    r"|^(?:انجاز |اعداد )?(?:ال)?(?:دراس|مراقب|تتبع|مواكب|حراس)")
_STUDY_AND_WORKS = re.compile(r"^(?:l )?etudes?\b.{0,40}?\b(?:et|,) (?:les )?(?:travaux|realisation|construction|execution)\b(?! de suivi)"
                              r"|^etude (?:fourniture|et installation)")
_BUY = re.compile(r"^(?:l |les |marches? (?:d |de ))*(?:achats?|acquisitions?|fournitures?|location)\b|^(?:ال)?(?:شراء|اقتناء|كراء|توريد)")
_ACQUIRE = re.compile(r"^(?:l )?(?:achats?|acquisitions?)\b|^(?:ال)?(?:شراء|اقتناء)")
_INSTALL = re.compile(r"\b(?:pose|installation|mise en (?:service|place|oeuvre)|travaux|montage)\b|تركيب|وضع|اشغال")
_WORKS = re.compile(r"^(?:l |les |marches? (?:de )?)*(?:travaux|construction|amenagement|refection|renforcement|elargissement|rehabilitation)\b"
                    r"|^(?:ال)?(?:اشغال|بناء|تهييه|تهيئه|توسيع|ترميم)")


def category(heading: str | None, nature: str | None, obj: str) -> tuple[str | None, str | None]:
    """What the line's own words say wins over a heading carried from above; a buyer's nature cell wins over a heading."""
    flat = _flat(obj)
    if _STUDY.search(flat) and not _STUDY_AND_WORKS.search(flat):
        said = "services"
    elif _BUY.search(flat) and not _INSTALL.search(flat):
        said = "fournitures"
    elif _WORKS.search(flat):
        said = "travaux"
    else:
        said = None
    if not said or said == heading or (heading == "services" and said == "fournitures" and not _ACQUIRE.search(flat)):
        return heading, None        # renting, or supplying staff, is a service
    own = bool(re.search(r"travaux|fourniture|service|equipement|اشغال|توريد|خدمات", _flat(nature or "")))
    if heading and own and said != "services":      # the buyer classed this very line; "travaux de maintenance" can be a service
        return heading, None
    return said, "own_words" if heading else "no_heading"


# --- months and year ---------------------------------------------------------------------

_YEAR = re.compile(r"20[23]\d")


def period(text: str | None, estimate_text: str | None, month_from, month_to, budget_year) -> tuple[str | None, str | None, str | None]:
    """(first month, last month, rule). Repairs OCR of the usual forms; else the month found in the amount column."""
    if month_from:
        return month_from, month_to, None
    if text:
        t = _flat(text.replace("€", "e").replace("/", " / "))
        if m := re.search(r"\b(\d{1,2}) (20[23]\d)\b", t):                  # "Mois 07/2026", "06/2026 P”.,"
            found = parse_period(f"{m[1]}/{m[2]}", budget_year)
            if found[0]:
                return *found, "ocr_repaired"
        # "25ME TRIMESTRE", "47 trimestre", "27€ trimestre": an ordinal whose letters were read as digits
        if m := re.search(r"\b([1-4])(?:\d{0,2}(?:e|er|ere|me|eme|fme)?|(?:er|ere|e|em|eme|fme) ?)\s*(tri ?m|sem)", t):
            if not (m[2] == "sem" and int(m[1]) > 2):
                found = parse_period(f"{m[1]} {'trimestre' if m[2].startswith('tri') else 'semestre'} "
                                     f"{y[0] if (y := _YEAR.findall(t)) else ''}", budget_year)
                if found[0]:
                    return *found, "ocr_repaired"
    if estimate_text and _is_date(estimate_text):
        found = parse_period(estimate_text, budget_year)
        if found[0] and found[0] != found[1]:       # a year alone says nothing new
            found = (None, None) if re.fullmatch(r"\D*20[23]\d\D*", estimate_text) else found
        if found[0]:
            return *found, "read_in_amount_column"
    return None, None, None


def launch_year(budget_year: int | None, month_from: str | None, period_text: str | None, estimate_text: str | None,
                rule: str | None) -> tuple[int | None, str | None]:
    """The year in the line's own month beats the heading above the table."""
    if month_from:
        source = estimate_text if rule == "read_in_amount_column" else period_text
        year = int(month_from[:4])
        if year != budget_year and str(year) in (source or ""):
            return year, "year_in_period"
    return budget_year, None


def period_kind(label: str | None) -> str | None:
    """What the month is about, from the column title."""
    key = _flat(label or "")
    if re.search(r"ouverture|فتح", key):
        return "bid_opening"
    if re.search(r"publi|lancement|اعلان|نشر|طرح", key):
        return "launch"
    return "execution" if re.search(r"execution|تنفيذ", key) else None


# --- estimate ----------------------------------------------------------------------------

_UNITS = re.compile(r"(?i)درهم|در\s?هم|د\.?م\b|\b(?:lot|n°|max|min|ttc|tcc|t\.t\.c|tic|ht|hors taxes?|dirhams?|k?dhs?|mdhs?|mad|mille|millions?|"
                    r"estimation|pr[ée]visionnelle)\b|(?<=\d)(?:dhs?|kdhs?|mdhs?)\b")


def _is_date(text: str) -> bool:
    """'MAI 2026', '2026', 'يونيو 2028': no other number in the cell."""
    return bool(re.search(r"(?<!\d)20[23]\d(?!\d)", text)) and not re.sub(r"\D", "", _YEAR.sub("", text, count=1))


def estimate(text: str | None, value: float | None, label: str | None, ocr: bool) -> tuple[float | None, str, str | None]:
    """(amount in MAD, status, rule). Typed files are confirmed; a scan read once by OCR is a single reading."""
    status = SINGLE if ocr else CONFIRMED
    if not text:
        return None, MISSING, None
    if _is_date(text):
        return None, REJECTED, "date_in_amount_column"
    if re.search(r"/\s*(?:mois|jour|an)\b|par mois", text, re.I):
        return None, REJECTED, "price_per_month"
    if value is not None:
        rest = re.findall(r"[^\W\d_]", _UNITS.sub(" ", text))
        if ocr and value < 20_000 and len(rest) >= 2:       # "A4 100€ Aer"
            return None, REJECTED, "unreadable"
        return value, status, None
    if m := re.fullmatch(r"\W*(0{2},0{2}|0{3},0{2})\s+(\d{1,3}(?:\s\d{3})*)\D*", text):      # Arabic order: '000,00 400' = 400 000,00
        zeros, head = m[1].split(",")[0], re.sub(r"\D", "", m[2])
        found = float(head + zeros) if len(zeros) == 3 else None
        return (found, status, "arabic_order") if found else (None, MISSING, "unreadable")
    if m := re.fullmatch(r"\W*(\d{1,3}(?: ?\d{3})+)[.,](\d{2})\D*", text):      # '14 000000,00'
        return float(re.sub(r"\D", "", m[1]) + "." + m[2]), status, "spacing_repaired"
    lots = re.split(r"(?i)\blot\s*(?:n°)?\s*\d+\s*:", text)[1:]
    if len(lots) > 1:
        parts = [parse_estimate(p, label or "") for p in lots]
        if all(parts):
            return sum(parts), status, "sum_of_lots"
    if re.fullmatch(r"\W*[0٠]\W*(?:[0٠]\W*)*", _UNITS.sub(" ", text)):
        return None, MISSING, "printed_as_zero"
    return None, MISSING, "unreadable" if _NUMBER.search(text) else "no_number"


# --- procedure and small firms -------------------------------------------------------------

def procedure(text: str | None) -> str | None:
    """open | simplified | purchase_order | negotiated | architects | contest | agreement | several; None if absent or unclear."""
    if not text:
        return None
    t = re.sub(r"(?<=[a-z]) ?0 ?(?=[0o]\b)|\b0(?= ?o\b)", "o", _flat(text).replace("_", "").replace("oulad", "o"))
    t = re.sub(r"\ba ?[o0] ?[o0]\b", "aoo", t)
    found = set()
    if re.search(r"simplifi|\ba ?[o0] ?[o0]? ?s\b|مبسط", t):
        found.add("simplified")
    if re.search(r"\bb ?c\b|bons? d[eu] ?com|\bbon\b.*\bcom|سندا?ت? ?(?:ال)?طلب|دات (?:ال)?طلب", t):
        found.add("purchase_order")
    if re.search(r"negoci|تفاوض", t):
        found.add("negotiated")
    if re.search(r"architect|معمار", t):
        found.add("architects")
    elif re.search(r"concours|مبارا", t):
        found.add("contest")
    if re.search(r"convention|اتفاقي", t):
        found.add("agreement")
    if re.search(r"ap+els? ?d ?offres?|\ba ?[o0]\b|\baa?[o0]+[a-z]?\b|\ba ?o ?o ?[ni]\b|\ba o ?ouvert|طلب ?(?:ال)?عرو|عرو\w مفتوح", t) and "simplified" not in found:
        found.add("open")
    return None if not found else found.pop() if len(found) == 1 else "several"


def small_firms(text: str | None) -> bool | None:
    """Reserved for small firms and cooperatives? None when the cell is empty or unreadable."""
    t = _flat(text or "")
    if re.match(r"non\b|لا\b", t) or t == "9":          # 9: the Arabic لا as read on scans
        return False
    if re.match(r"oui\b|o$|نعم|(marches? )?(a )?(reserve|destine)|t?pme|tpe\b|p m e\b|petites? et moyennes?", t) or re.search(r"المقاول\S* الصغ", t):
        return True
    return None


# --- readability -----------------------------------------------------------------------------

def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z\u0621-\u064a]{3,}", _flat(text))


def vocabulary(typed: list[str], scanned: list[str]) -> frozenset[str]:
    """Words of typed texts, and words that at least three scanned texts share: OCR noise rarely repeats itself."""
    count = Counter(w for t in scanned for w in set(_tokens(t)))
    return frozenset(w for t in typed for w in _tokens(t)) | frozenset(w for w, n in count.items() if n >= 3)


def join_broken(text: str, words: frozenset[str]) -> str:
    """'RELA- TIFS' -> 'RELATIFS': words cut at the end of a line, joined only when that gives a known word."""
    def fix(m: re.Match) -> str:
        whole, parts = normalize_name(m[1] + m[2]), (normalize_name(m[1]), normalize_name(m[2]))
        return m[1] + m[2] if whole in words and not all(p in words for p in parts) else m[0]
    return re.sub(r"([^\W\d_]+)[-\u00ad] ([^\W\d_]+)", fix, text)


ENOUGH = 60     # letters in known words that make a line readable however many place names surround them


def issue(obj: str, project: str | None, buyer: str, ocr: bool, words: frozenset[str]) -> str | None:
    """Why the line cannot be matched or counted: 'unreadable' (OCR noise) or 'no_subject' ("Travaux", the buyer's own name)."""
    tokens = _tokens(obj)
    known = sum(len(w) for w in tokens if w in words)
    letters = len(re.sub(r"[\W\d_]+", "", obj))
    share = (0.4 if letters > 30 else 0.25) * (0.5 if re.search(r"[\u0621-\u064a]", obj) else 1)     # few Arabic texts to learn words from
    if not tokens or (ocr and known < share * letters and known < ENOUGH):
        return "unreadable"
    if re.search(r"\d{2}|\b[A-Z]{2,}\d", obj):        # a road, a kilometre, a lot, a station (SP1): a subject even without words
        return None
    own = {w for w in _tokens(f"{obj} {project or ''}")} - _STOP - set(_tokens(buyer))
    return None if any(not _TYPE_WORD.match(w) or w.startswith("equip") for w in own) else "no_subject"
