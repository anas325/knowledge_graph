"""Match a place name from a document to a seed commune (HCP code).

Matching is restricted to the provinces the document is about (for tenders, the portal's place
of execution), so homonyms elsewhere in Morocco never match. Outcomes:

- "commune":        matched a commune, préfecture d'arrondissements or arrondissement
- "province_only":  the province itself (code = HCP province code, kind "province"): the place
                    named is the province (its same-name town is not assumed, unless the province
                    is a single commune, the buyer is the town's commune, or the text says
                    "commune de X" / "ville de X"), or no place was given but the text says
                    "Province de X". Counts toward the milestone-4 gate (PRD), at lower precision.
- "multi_place":    several places (a road "Casablanca-Daourat-El Jadida", a list of communes)
- "region":         a region, old region or area above province level ("Doukkala", "Casablanca-Settat")
- "outside_region": a province or commune outside the document's region ("Rabat" for a Settat tender)
- "unmatched":      a name not in the seed list: per the PRD, a probable matching error
- "none":           no place given

Names are tried as written, then without a market-day prefix ("Khmiss Zmamra" -> "Zmamra"), then
by consonant skeleton ("Zemamra" ~ "Zmamra"). Places below commune level (districts, douars) can
be added by hand to seed/place_aliases.csv. When the place gives no commune, a known facility named
in the text (seed/facility_aliases.csv, each entry with its source) can: "Centre Logistique SNTL de
Mohammedia" is in Ain Harrouda, not Mohammedia.

If there is still no commune, weaker evidence is tried in this order, and `how` says which was used:
"commune de X" / "arrondissement X" in the notice; the buyer, when it is a commune (it works on its
own territory); the province the text names; last, the portal's place of execution when it is one
province and the object names no other. Works over several provinces keep no single place. A whole city is narrowed
to an arrondissement when the title names exactly one.
"""

import csv
import difflib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from common.names import normalize_name

COMMUNES = Path(__file__).parent / "communes.csv"
ALIASES = Path(__file__).parent / "place_aliases.csv"
FACILITIES = Path(__file__).parent / "facility_aliases.csv"
_FILLER = {"de", "d", "du", "des", "la", "le", "les", "l", "el", "al", "commune", "communes", "ville",
           "arrondissement", "arrondissements", "prefecture", "province", "municipalite", "ct", "c", "t",
           "zone", "industrielle", "quartier"}
# Weekly-market prefixes in rural place names (Thursday, Sunday, Monday...). Some official names
# keep them (Had Soualem, Khmis Ksiba), so they are only dropped when the full name does not match.
_MARKET_DAY = {"khemis", "khmis", "khmiss", "khamis", "had", "tnine", "tleta", "larbaa", "arbaa",
               "sebt", "jemaa", "jamaa", "souk"}
# Historical regions and areas above province level that notices still use.
_AREAS = {"doukkala", "abda", "chaouia", "ouardigha", "tadla", "grand casablanca", "doukkala abda",
          "chaouia ouardigha", "casa settat", "casablanca settat"}
_PRECISION = {"arrondissement": 0, "prefecture_arrondissements": 1, "commune": 2}
FUZZY_CUTOFF = 0.85
MAX_PROVINCES_FOR_TEXT_CLUES = 3   # above this the notice is multi-site; facility/province clues are skipped


@lru_cache(maxsize=50_000)   # the same seed names are compared for every notice
def place_key(name: str) -> str:
    """'Arrondissement d'Aïn-Sebaâ' -> 'ain sebaa'; 'C.T. Sidi Rahal' -> 'sidi rahal'."""
    words = re.sub(r"[^a-z0-9]+", " ", normalize_name(name)).split()
    return " ".join(w for w in words if w not in _FILLER)


def skeleton(key: str) -> str:
    """Consonants only, doubles collapsed: 'zemamra' and 'zmamra' -> 'zmmr' -> 'zmr'."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouy ]", "", key))


def _skeleton_usable(key: str) -> bool:
    """At least 3 consonants before collapsing, so short names are never matched by skeleton."""
    return len(re.sub(r"[aeiouy ]", "", key)) >= 3


def _without_market_day(key: str) -> str | None:
    words = key.split()
    return " ".join(words[1:]) if len(words) > 1 and words[0] in _MARKET_DAY else None


@dataclass(frozen=True)
class Match:
    outcome: str            # see module docstring
    code: str | None = None
    name: str | None = None
    kind: str | None = None
    how: str | None = None  # exact | fuzzy | alias | market day | skeleton | ... (+ ", other province")


@lru_cache(maxsize=1)
def _rows() -> tuple[dict, ...]:
    with COMMUNES.open(encoding="utf-8") as f:
        return tuple(csv.DictReader(f))


@lru_cache(maxsize=1)
def _by_code() -> dict[str, dict]:
    return {r["code"]: r for r in _rows()}


@lru_cache(maxsize=1)
def _aliases() -> tuple[dict, ...]:
    if not ALIASES.exists():
        return ()
    with ALIASES.open(encoding="utf-8") as f:
        return tuple(r for r in csv.DictReader(f) if not r["place"].startswith("#"))


def _closest(key: str, keys) -> str | None:
    if key in keys:
        return key
    close = difflib.get_close_matches(key, list(keys), n=1, cutoff=FUZZY_CUTOFF)
    return close[0] if close else None


def _lookup(key: str, rows: list[dict]) -> tuple[list[dict], str | None]:
    """Rows named `key`: exact, fuzzy, without a market-day prefix, then same consonant skeleton."""
    index: dict[str, list[dict]] = {}
    for r in rows:
        index.setdefault(place_key(r["name"]), []).append(r)
    hit = _closest(key, index)
    if hit:
        return index[hit], "exact" if hit == key else "fuzzy"
    short = _without_market_day(key)
    if short and (hit := _closest(short, index)):
        return index[hit], "market day"
    sk = skeleton(key)
    if _skeleton_usable(key):
        hits = [k for k in index if skeleton(k) == sk]
        if len(hits) == 1:   # ambiguous skeletons are not guessed
            return index[hits[0]], "skeleton"
    return [], None


def _pick(cands: list[dict], how: str) -> Match:
    # Same name at several levels (Hay-Hassani préfecture and arrondissement): keep the most precise.
    r = min(cands, key=lambda r: _PRECISION[r["kind"]])
    return Match("commune", r["code"], r["name"], r["kind"], how)


def _province_closest(key: str, keys) -> str | None:
    hit = _closest(key, keys)
    if hit:
        return hit
    sk = skeleton(key)
    hits = [k for k in keys if _skeleton_usable(key) and skeleton(k) == sk]
    return hits[0] if len(hits) == 1 else None


_TOWN_WORDS = re.compile(r"\b(?:commune|municipalite|ville|pachalik)\s+(?:urbaine\s+|rurale\s+)?(?:de\s+|d\s+)?"
                         r"([a-z0-9]+(?:\s+[a-z0-9]+){0,2})")


# "à Médiouna, province de Médiouna": the town, then its province.
_TOWN_THEN_PROVINCE = re.compile(r"\ba ([a-z0-9]+(?: [a-z0-9]+)?) province (?:de |d )?\1\b")


def _names_town(phrase_text: str, names: set[str]) -> bool:
    """True if the text says "commune de X" / "municipalité de X" / "ville de X" / "à X province de X"
    for one of `names`."""
    flat = re.sub(r"[^a-z0-9]+", " ", normalize_name(phrase_text))
    if any(_province_closest(place_key(m.group(1)), names) for m in _TOWN_THEN_PROVINCE.finditer(flat)):
        return True
    for m in _TOWN_WORDS.finditer(flat):
        words = place_key(m.group(1)).split()
        for n in range(len(words), 0, -1):   # "ville de benslimane province" -> try "benslimane"
            if _province_closest(" ".join(words[:n]), names):
                return True
    return False


def _match_one(key: str, wanted: set[str], by_province: dict[str, list[dict]], text: str,
               buyer: str = "") -> Match:
    rows = [r for k in wanted for r in by_province[k]] or list(_rows())

    for a in _aliases():
        if place_key(a["place"]) == key and (not wanted or place_key(a["province"]) in wanted):
            r = _by_code().get(a["code"])
            if r:
                return Match("commune", r["code"], r["name"], r["kind"], "alias")

    # The name is the province itself: its same-name commune is only one of several.
    province = _province_closest(key, wanted)
    if province:
        communes = [r for r in by_province[province] if r["kind"] == "commune"]
        big = [r for r in communes if int(r["population"] or 0) >= 10_000]   # Casablanca (+ tiny Méchouar)
        cands, _ = _lookup(key, communes)
        if cands and len(big) == 1:
            return _pick(cands, "single-commune province")
        names = {key} | {place_key(r["name"]) for r in cands}
        # The town is meant when the buyer is the town's own commune ("Commune de Benslimane"),
        # or the notice says "commune de X" / "ville de X".
        if cands and buyer and _names_town(buyer, names):
            return _pick(cands, "buyer is the town's commune")
        if cands and _names_town(text, names):
            return _pick(cands, '"commune/ville de" in text')
        first = by_province[province][0]
        return Match("province_only", first["province_code"], first["province"], "province", "province named")

    cands, how = _lookup(key, rows)
    if cands:
        return _pick(cands, how)
    # Portal places are sometimes wrong: look in the rest of the region before giving up.
    regions = {r["region_code"] for r in rows}
    cands, how = _lookup(key, [r for r in _rows() if r["region_code"] in regions])
    if cands and how != "fuzzy":   # "Ouled Ziane" (Casablanca bus station) is not "Ouled Zidane" (Berrechid)
        return _pick(cands, f"{how}, other province ({cands[0]['province']})")

    if key in _AREAS or key in {place_key(r["region"]) for r in _rows()}:
        return Match("region")
    elsewhere = [r for r in _rows() if r["region_code"] not in regions
                 and key in (place_key(r["name"]), place_key(r["province"]))]
    if elsewhere:
        return Match("outside_region", how=elsewhere[0]["region"])
    return Match("unmatched")


def _flat(text: str) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", normalize_name(text)).split()) + " "


@lru_cache(maxsize=1)
def _facilities() -> tuple[dict, ...]:
    if not FACILITIES.exists():
        return ()
    with FACILITIES.open(encoding="utf-8") as f:
        return tuple(csv.DictReader(f))


def _facility(text: str, buyer: str, wanted: set[str]) -> Match | None:
    """A known facility named in the text (seed/facility_aliases.csv, each entry sourced)."""
    flat, flat_buyer = _flat(text), _flat(buyer)
    for f in _facilities():
        if _flat(f["facility"]) not in flat:
            continue
        if f["buyer"] and _flat(f["buyer"]) not in flat_buyer:
            continue
        if wanted and place_key(f["province"]) not in wanted:
            continue
        r = _by_code().get(f["code"])
        if r:
            return Match("commune", r["code"], r["name"], r["kind"], f"facility list ({f['confidence']})")
    return None


_COMMUNE_WORDS = re.compile(r"\b(?:communes?|conseil communal|municipalite|(?:prefecture d )?arrondissements?)\s+"
                            r"(?:(?:urbaine|rurale|territoriale)\s+)?(?:(?:de|d|du)\s+)?"
                            r"(?=([a-z0-9]+(?:\s+[a-z0-9]+){0,3}))")


def _communes_named(text: str, wanted: set[str], by_province: dict[str, list[dict]]) -> Match | None:
    """The one commune or arrondissement written as "commune de X" / "arrondissement X", if only one is."""
    rows = [r for k in wanted for r in by_province[k]]
    found: dict[str, Match] = {}
    for m in _COMMUNE_WORDS.finditer(_flat(text)):
        words = place_key(m.group(1)).split()
        for n in range(len(words), 0, -1):   # "ouled ameur province" -> try "ouled ameur"
            cands, how = _lookup(" ".join(words[:n]), rows)
            if cands:
                hit = _pick(cands, how)
                found[hit.code] = hit
                break
    return next(iter(found.values())) if len(found) == 1 else None


def _portal_place(objet: str, wanted: set[str], by_province: dict[str, list[dict]]) -> Match | None:
    """The portal's place of execution, when it is one province and the object names no other one."""
    if len(wanted) != 1:
        return None
    rows = by_province[next(iter(wanted))]
    region = place_key(rows[0]["region"])
    title = " " + place_key(objet) + " "
    title = title.replace(f" {region} ", " ")
    if any(f" {p} " in title for p, r in by_province.items() if p not in wanted):
        return None     # "secteur Casablanca-Daourat-El Jadida": more than the portal's province
    big = [r for r in rows if r["kind"] == "commune" and int(r["population"] or 0) >= 10_000]
    if len(big) == 1:   # Casablanca: the province is one commune
        return _pick(big, "portal place, single-commune province")
    return Match("province_only", rows[0]["province_code"], rows[0]["province"], "province", "portal place")


_PROVINCE_IN_TEXT = re.compile(r"\b(?:province|prefecture|conseil provincial|conseil prefectoral)\s+(?:d\s+|de\s+)?([a-z0-9]+(?:\s+[a-z0-9]+){0,2})")


def _province_in_text(text: str, wanted: set[str], by_province: dict[str, list[dict]]) -> Match | None:
    """'... - Province d'El Jadida -' in the object or notice: the works span that province."""
    for m in _PROVINCE_IN_TEXT.finditer(_flat(text)):
        words = place_key(m.group(1)).split()
        for n in range(len(words), 0, -1):
            hit = _province_closest(" ".join(words[:n]), wanted)
            if hit:
                first = by_province[hit][0]
                return Match("province_only", first["province_code"], first["province"], "province",
                             "province named in text")
    return None


def match_commune(locality: str | None, provinces: list[str], text: str = "", buyer: str = "",
                  objet: str = "") -> Match:
    """Match a place to a commune, or failing that to a province, from the best evidence available
    (see the module docstring). Province-level results carry the province code (kind 'province')."""
    by_province: dict[str, list[dict]] = {}
    for r in _rows():
        by_province.setdefault(place_key(r["province"]), []).append(r)
    wanted = {k for p in provinces if (k := _closest(place_key(p), by_province))}
    m = _match_locality(locality, wanted, by_province, text, buyer)
    if len(wanted) > MAX_PROVINCES_FOR_TEXT_CLUES:
        return m   # a national, multi-site notice: a facility named in it is one site among many
    if m.outcome in ("province_only", "none", "unmatched"):
        m = _facility(text, buyer, wanted) or m
    if m.outcome in ("province_only", "none", "unmatched") and wanted:
        named = _communes_named(text, wanted, by_province)
        own = _communes_named(buyer, wanted, by_province)
        if named:
            m = Match(named.outcome, named.code, named.name, named.kind, f"commune named in text ({named.how})")
        elif own:
            m = Match(own.outcome, own.code, own.name, own.kind, f"buyer is the commune ({own.how})")
    # A whole city, but the title says which part: "Préfecture d'Arrondissements d'Ain Sebaâ ... à Casablanca".
    if m.kind == "commune" and wanted:
        part = _communes_named(objet, wanted, by_province)
        if part and part.kind != "commune" and part.code != m.code \
                and _by_code()[part.code]["province_code"] == _by_code()[m.code]["province_code"]:
            m = Match(part.outcome, part.code, part.name, part.kind, f"arrondissement named in the title ({part.how})")
    # A region ("Casablanca-Settat") or a place outside it (the buyer's head office) is no better than none.
    if m.outcome in ("none", "unmatched", "region", "outside_region"):
        m = _province_in_text(text, wanted, by_province) or _portal_place(objet, wanted, by_province) or m
    return m


def _match_locality(locality: str | None, wanted: set[str], by_province: dict[str, list[dict]],
                    text: str, buyer: str) -> Match:
    if not locality or not place_key(locality):
        return Match("none")

    whole = _match_one(place_key(locality), wanted, by_province, text, buyer)
    parts = [place_key(p) for p in re.split(r"\s*(?:-|,|/|;|\bet\b)\s*", normalize_name(locality))]
    parts = [p for p in parts if p]
    if whole.outcome != "unmatched" or len(parts) < 2:
        return whole

    # Compound names: "Mansouria-Benslimane" (commune + its province), "Casablanca-Daourat-El Jadida" (a road).
    results = [(p, _match_one(p, wanted, by_province, text, buyer)) for p in parts]
    communes = {m.code: m for _, m in results if m.outcome == "commune"}
    if len(communes) == 1:
        m = next(iter(communes.values()))
        # Only the commune plus its own province or region ("Mansouria-Benslimane"); another
        # province alongside it means several places ("Casablanca-Daourat-El Jadida", a road).
        own = {place_key(_by_code()[m.code]["province"]), place_key(_by_code()[m.code]["region"])}
        if all(r.outcome in ("commune", "unmatched", "region") or
               (r.outcome == "province_only" and _province_closest(p, own)) for p, r in results):
            if not any(r.outcome == "unmatched" for _, r in results) or len(parts) == 2:
                return Match("commune", m.code, m.name, m.kind, f"{m.how}, part of a compound name")
        return Match("multi_place")
    if len(communes) > 1:
        return Match("multi_place")
    results = [r for _, r in results]
    for outcome in ("province_only", "region", "outside_region"):
        if any(m.outcome == outcome for m in results):
            return Match(outcome)
    return Match("unmatched")
