"""Winner names -> companies: one key per company, joint bids split into members.

Names merge by themselves only when they differ by legal form, "Société"/"Sté", "L'" before "Etablissement", a trailing
acronym or town, spaces or marks. Spelling look-alikes ("ORTIS MAROC" / "OTIS MAROC") are suggested by look_alikes() and merge only once
approved in seed/company_aliases.csv: two different firms can be one letter apart.
"""

import csv
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from common.names import normalize_name
from seed.match import COMMUNES
from tenders.extract import clean_winner

ALIASES = Path(__file__).parents[1] / "seed" / "company_aliases.csv"

_LEGAL = r"(?:s\.?\s?a\.?\s?r\.?\s?l\.?|s\.?a\.?s\.?|s\.?n\.?c\.?|s\.?l\.?u\.?|s\.?a\.?)(?:[\s.\-/]*(?:d['’\s]*)?a\.?\s?u\b\.?)?"
_TRAILING_LEGAL = re.compile(rf"(?:[\s.,\-(]|(?<=\w)\.)+(?:{_LEGAL}|a\.?u\.?)\s*\)?[\s.,;:\-]*$")
_LEADING = re.compile(r"^(?:(?:la|l['’])\s*)?(?:societe|ste)(?:\b|(?=\d))[\s.:]*|^l\s?['’]\s?(?=etablissements?\b)")      # also "Sté2LA", "L'Etablissement"
_ACRONYM = re.compile(r"\s*\(\s*[a-z0-9.]{2,7}\s*\)\s*$")
_LEGAL_THEN_TOWN = re.compile(rf"^(.*?[\s.]{_LEGAL})[\s,/(\-]+([a-z' \-]+?)\)?$")
_MARK_THEN_TOWN = re.compile(r"^(.*?)\s*(?:\s-\s?|/|,|\(|\sa\s)\s*([a-z' \-]+?)\)?$")      # "GFTR à Salé"


@lru_cache(maxsize=1)
def _towns() -> frozenset[str]:
    with COMMUNES.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return frozenset(normalize_name(v) for r in rows for v in (r["name"], r["province"]))


@lru_cache(maxsize=20_000)
def company_key(name: str) -> str:
    """'Sté ORTIS MAROC S.A.' -> 'ortismaroc'. Falls back to the whole name when nothing else is left."""
    whole = s = normalize_name(name)
    for rx in (_LEGAL_THEN_TOWN, _MARK_THEN_TOWN):
        if (m := rx.match(s)) and m.group(2).strip() in _towns() and len(m.group(1)) > 2:
            s = m.group(1)
    before = None
    while s != before:
        before = s
        s = _TRAILING_LEGAL.sub("", _ACRONYM.sub("", s)).strip()
    s = _LEADING.sub("", s) or s
    key = re.sub(r"[^a-z0-9]", "", s)
    return key if len(key) > 1 else re.sub(r"[^a-z0-9]", "", whole) or whole


_ADDRESS = re.compile(r"\s*\((?=[^()]*n\s*°)[^()]*\)", re.I)      # "(N°244 Q.I. ..., 1er étage - MARRAKECH)"


# --- joint bids ----------------------------------------------------------------------

_GROUP = re.compile(r"\bgroupem\s?ents?\b", re.I)
_GROUP_LEAD = re.compile(r"\b(?:le\s+)?groupem\s?ents?\b(?:\s+(?:conjoint|solidaire|momentan[eé]))*"
                         r"(?:\s+(?:de\s+|des\s+)?(?:soci[eé]t[eé]s|st[eé]s|entreprises))?\s*[:\-]?\s*", re.I)
_GROUP_SHORT = re.compile(r"^\W*(?:grpt?|gpt)\b[\s.:]*(?=\w)", re.I)      # "GRP : CAMPEZO/SMP"
_LEAD_FIRM = re.compile(r"^.*\bmandataire\s+(?:du|d['’]un)\s+(?=groupem)", re.I)
_ROLE = re.compile(r"\((?:[^()]*(?:chef de fil|mandataire)[^()]*)\)", re.I)
# Unambiguous borders: "... ET STE ..." and "... SARL ET ...".
_BEFORE_STE = re.compile(r"\s*(?:\bet\b|&|/|\+|,|;|-)\s*(?=(?:la\s+)?(?:soci[eé]t[eé]|st[eé])\b)", re.I)
_AFTER_LEGAL = re.compile(r"(\b(?:s\.?a\.?r\.?l\b\.?|s\.a\b\.?|slu\b)(?:[\s.]*(?:d['’])?a\.?u\b\.?)?)\s*(?:\bet\b|&|\+|;)\s*(?=\w)", re.I)
_WEAK = re.compile(r"\s*(?:&|/|\+|,|;)\s*|\s+et\s+|\s*[-—]+\s+|\s+[-—]+\s*", re.I)
_TIGHT_HYPHEN = re.compile(r"(?<=[A-Z0-9])-(?=[A-Z0-9])")      # "GTR-GTIC", only when nothing else separates: "GL-TRA" is one firm
_JOINING = re.compile(r"^(?:(?:entre|et|des?|du|la)\b[\s:]*|(?:soci[eé]t[eé]s?|st[eé]s?)\b[\s:.]*)+(?=\S)", re.I)
# After "et", these continue one company's name: "Travaux Divers ET Fournitures".
_CONTINUES = re.compile(r"(?:d['’e]|des?|du|fournitures?|services?|travaux|am[eé]nagements?|n[eé]goces?|construction|commerce|"
                        r"entretien|[eé]quipements?|maintenance|signalisation|solutions?|projets?|b[aâ]timents?|fils|fr[eè]res|cie)\b", re.I)


def split_winner(printed: str) -> tuple[list[str], bool]:
    """(members, is_group). One member with is_group = a joint bid whose members could not be told apart."""
    s = _GROUP_SHORT.sub("Groupement ", _ADDRESS.sub("", _ROLE.sub(" ", printed)))
    s = _LEAD_FIRM.sub("", s)
    named = bool(_GROUP.search(s))
    body = " ".join(re.sub(r"[«»\"“”]", " ", _GROUP_LEAD.sub(" ", s)).split()).strip(" :;,-—")
    parts = _clean(_AFTER_LEGAL.sub("\\1\0", _BEFORE_STE.sub("\0", body)).split("\0"))
    if len(parts) < 2 and named:
        parts = _clean(_join_continuations(_WEAK.split(body)))
        if len(parts) < 2:
            parts = _clean(_TIGHT_HYPHEN.split(body))
    if len(parts) < 2:
        body = _JOINING.sub("", body) if named else body
        one = clean_winner(body) or clean_winner(printed) or printed
        return [one], named
    return [_JOINING.sub("", p) if re.match(r"(?:entre|et|des?)\b", p, re.I) else p for p in parts], True


def _join_continuations(parts: list[str]) -> list[str]:
    out: list[str] = []
    for p in parts:
        if out and _CONTINUES.match(p.strip()):
            out[-1] += " et " + p
        else:
            out.append(p)
    return out


def _clean(parts: list[str]) -> list[str]:
    names = [clean_winner(p) for p in parts if p and p.strip()]
    return [n for n in names if n and len(company_key(n)) > 1]


# --- look-alikes and approved aliases -------------------------------------------------

def load_aliases() -> tuple[dict[str, str], set[frozenset[str]]]:
    """(key -> key it is the same company as, pairs decided to be different)."""
    same, different = {}, set()
    with ALIASES.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            a, b = company_key(r["name"]), company_key(r["same_as"])
            if r["decision"] == "same" and a != b:
                same[a] = b
            elif r["decision"] == "different":
                different.add(frozenset((a, b)))
            elif r["decision"] not in ("same", "different"):
                raise ValueError(f"company_aliases.csv: decision must be 'same' or 'different': {r}")
    return same, different


def resolve(key: str, same: dict[str, str]) -> str:
    seen = set()
    while key in same:
        if key in seen:
            raise ValueError(f"company_aliases.csv: '{key}' is its own alias")
        seen.add(key)
        key = same[key]
    return key


def look_alikes(keys: list[str], decided: set[frozenset[str]], cutoff: float = 0.88) -> list[tuple[float, str, str]]:
    keys = sorted(k for k in keys if len(k) > 4)
    out = []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if abs(len(a) - len(b)) > 4 or frozenset((a, b)) in decided:
                continue
            m = SequenceMatcher(None, a, b)
            if m.quick_ratio() >= cutoff and (r := m.ratio()) >= cutoff:
                out.append((round(r, 2), a, b))
    return sorted(out, reverse=True)


def acronym_pairs(names: dict[str, str], decided: set[frozenset[str]]) -> list[tuple[str, str]]:
    """(key, key) where one company's name gives another's in brackets: "CONSTRUCTION TRAVAUX ROUTIER (CTR)" and "CTR"."""
    return [(a, b) for a, name in sorted(names.items()) for x in re.findall(r"\(([^()]{2,15})\)", name)
            if (b := company_key(x)) in names and b != a and frozenset((a, b)) not in decided]
