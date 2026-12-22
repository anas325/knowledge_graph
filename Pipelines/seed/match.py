"""Match a place name from a document to a seed commune (HCP code).

Matching is restricted to the provinces the document is about (for tenders, the portal's place
of execution), so homonyms elsewhere in Morocco never match. Outcomes:

- "commune":       matched a commune, préfecture d'arrondissements or arrondissement
- "province_only": the name is the province itself (its same-name commune is not assumed,
                   unless the province is a single commune or the text says "commune de X")
- "unmatched":     a name not in the seed list: per the PRD, a probable matching error
- "none":          no place given
"""

import csv
import difflib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from common.names import normalize_name

COMMUNES = Path(__file__).parent / "communes.csv"
_FILLER = {"de", "d", "du", "des", "la", "le", "les", "l", "el", "al", "commune", "communes", "ville",
           "arrondissement", "arrondissements", "prefecture", "province", "municipalite", "ct", "c", "t"}
_PRECISION = {"arrondissement": 0, "prefecture_arrondissements": 1, "commune": 2}
FUZZY_CUTOFF = 0.85


def place_key(name: str) -> str:
    """'Arrondissement d'Aïn-Sebaâ' -> 'ain sebaa'; 'C.T. Sidi Rahal' -> 'sidi rahal'."""
    words = re.sub(r"[^a-z0-9]+", " ", normalize_name(name)).split()
    return " ".join(w for w in words if w not in _FILLER)


@dataclass(frozen=True)
class Match:
    outcome: str            # commune | province_only | unmatched | none
    code: str | None = None
    name: str | None = None
    kind: str | None = None
    how: str | None = None  # exact | fuzzy | single-commune province | "commune de" in text


@lru_cache(maxsize=1)
def _rows() -> tuple[dict, ...]:
    with COMMUNES.open(encoding="utf-8") as f:
        return tuple(csv.DictReader(f))


def _closest(key: str, keys) -> str | None:
    if key in keys:
        return key
    close = difflib.get_close_matches(key, list(keys), n=1, cutoff=FUZZY_CUTOFF)
    return close[0] if close else None


def _lookup(key: str, rows: list[dict]) -> tuple[list[dict], str | None]:
    index: dict[str, list[dict]] = {}
    for r in rows:
        index.setdefault(place_key(r["name"]), []).append(r)
    hit = _closest(key, index)
    return (index[hit], "exact" if hit == key else "fuzzy") if hit else ([], None)


def _pick(cands: list[dict], how: str) -> Match:
    # Same name at several levels (Hay-Hassani préfecture and arrondissement): keep the most precise.
    r = min(cands, key=lambda r: _PRECISION[r["kind"]])
    return Match("commune", r["code"], r["name"], r["kind"], how)


def match_commune(locality: str | None, provinces: list[str], text: str = "") -> Match:
    if not locality or not place_key(locality):
        return Match("none")
    key = place_key(locality)
    by_province: dict[str, list[dict]] = {}
    for r in _rows():
        by_province.setdefault(place_key(r["province"]), []).append(r)
    wanted = {k for p in provinces if (k := _closest(place_key(p), by_province))}
    rows = [r for k in wanted for r in by_province[k]] or list(_rows())

    # The name is the province itself: its same-name commune is only one of several.
    province = _closest(key, wanted)
    if province:
        communes = [r for r in by_province[province] if r["kind"] == "commune"]
        big = [r for r in communes if int(r["population"] or 0) >= 10_000]   # Casablanca (+ tiny Méchouar)
        said = re.search(r"\b(commune|municipalite|ville)\s+(urbaine\s+)?(de\s+|d )?" +
                         re.escape(key.split()[0]), re.sub(r"[^a-z0-9]+", " ", normalize_name(text)))
        cands, _ = _lookup(key, communes)
        if cands and len(big) == 1:
            return _pick(cands, "single-commune province")
        if cands and said:
            return _pick(cands, '"commune de" in text')
        return Match("province_only")

    cands, how = _lookup(key, rows)
    if cands:
        return _pick(cands, how)
    # Portal places are sometimes wrong: look in the rest of the region before giving up.
    regions = {r["region_code"] for r in rows}
    cands, how = _lookup(key, [r for r in _rows() if r["region_code"] in regions])
    if cands:
        return _pick(cands, f"{how}, other province ({cands[0]['province']})")
    return Match("unmatched")
