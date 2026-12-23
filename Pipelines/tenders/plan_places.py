"""
Link a planned contract (tender_plan_items) to a seed commune or province, by rules.

Evidence, best first:

1. The buyer, when it is a commune or an arrondissement: it buys for its own territory, whatever the
   cell says ("Siège", "Magasin général"). A city narrows to the one arrondissement the row names.
2. A place of the buyer's area named in the place cell, then in the project title, then in the object.
3. A known site (seed/facility_aliases.csv), e.g. Mohammed V airport.
4. The buyer's own province, when it has one ("buyer's area": weaker, the row itself names no place).

National buyers name places all over Morocco. A name counts only if it is not shared by communes
of different provinces, unless the row also names the province. Names must match exactly (accents, "ouled" /
"oulad" and articles aside): nothing is guessed from a near-miss in free text.

The outcomes are those of seed.match, plus "national" (no place named, buyer works everywhere).
Computed when read, like the places of open notices, so a better seed list needs no new run.
"""

import re
from functools import lru_cache

from common.names import normalize_name
from seed.match import Match, _aliases, _by_code, _closest, _facility, _lookup, _pick, _rows, place_key

REGION = "06"
_CASABLANCA = "6141010"
# Provinces of the portal's old region codes, for homonyms inside the region.
_BRANCH = {"RGC": ("casablanca", "mohammadia", "nouaceur", "mediouna"),
           "RCO": ("settat", "berrechid", "benslimane"),
           "RDA": ("el jadida", "sidi bennour")}
_SPELLINGS = [(r"\bouled\b", "oulad"), (r"\bo\b(?= [a-z]{3})", "oulad"), (r"\bcasa\b", "casablanca"),
              (r"\bmohammedia\b", "mohammadia"), (r"\b(?:my|moulay) (?=rachid|rchid)", "moulay "),
              (r"\brchid\b", "rachid"), (r"\baberrechid\b", "berrechid"), (r"\bjadida\b", "el jadida"),
              (r"\bel el\b", "el"), (r"\bain sbaa\b", "ain sebaa"), (r"\bnouasseur\b", "nouaceur"),
              (r"\bmoulay abdellah\b", "my abdellah"), (r"\bben? ?m ?sic?k\b|\bben m sick\b|\bber msik\b", "ben m sick"),
              (r"\boulad saleh\b", "oulad salah"), (r"\bbrouj\b", "borouj"), (r"\bechall?alate\b", "ech challalate"),
              (r"\bzouiat\b", "zaouiat"), (r"\bnouceur\b|\bnoua ceur\b", "nouaceur"), (r"\btaroudant\b", "taroudannt"),
              (r"\bالدارالبيضاء\b", "الدار البيضاء")]
# Named after one city but working beyond its province.
_WIDER = re.compile(r"\b(al omrane|agence urbaine|circonscription|region|regional|regionale|grand casablanca|grande wilaya)\b")
_ARABIC = str.maketrans("أإآىةگ", "اااي\u0647ك")
_TOWN = r"(?:commune|ville|centre|municipalite|cr|cu|ct|c t|جماعه|مدينه|بلديه)(?: urbaine| rurale| territoriale)?(?: de la ville)?(?: de| d)? ?"


def _flat(text: str) -> str:
    key = normalize_name(text or "").translate(_ARABIC)
    key = re.sub(r"[\u200e\u200f\u0640\u064b-\u0652]", "", key)
    key = " ".join(re.sub(r"[^a-z0-9\u0621-\u064a]+", " ", key).split())
    for rx, new in _SPELLINGS:
        key = re.sub(rx, new, key)
    return " ".join(key.split())


@lru_cache(maxsize=1)
def _names() -> dict[str, list[dict]]:
    """Every commune and arrondissement name in Morocco, as _flat() writes it."""
    out: dict[str, list[dict]] = {}
    for r in _rows():
        out.setdefault(_flat(r["name"]), []).append(r)
        if r["name_ar"] and r["kind"] == "commune":
            out.setdefault(re.sub(r"^جماعه ", "", _flat(r["name_ar"])), []).append(r)
    for a in _aliases():
        out.setdefault(_flat(a["place"]), []).append(_by_code()[a["code"]])
    return out


@lru_cache(maxsize=1)
def _provinces() -> dict[str, dict]:
    out = {_flat(r["province"]): r for r in _rows()}
    for r in _rows():       # in Arabic, a province is known by its main town's name
        if r["kind"] == "commune" and r["name_ar"] and _flat(r["name"]) == _flat(r["province"]):
            out.setdefault(re.sub(r"^جماعه ", "", _flat(r["name_ar"])), r)
    return out


@lru_cache(maxsize=1)
def _regions() -> set[str]:
    return {_flat(r["region"]) for r in _rows()}


@lru_cache(maxsize=1)
def _known() -> frozenset[str]:
    return frozenset(_names()) | frozenset(_provinces())


def _province(row: dict, how: str) -> Match:
    """A province; one that is a single commune (Casablanca) is that commune."""
    big = [r for r in _rows() if r["province_code"] == row["province_code"] and r["kind"] == "commune"
           and int(r["population"] or 0) >= 10_000]
    if len(big) == 1:
        return _pick(big, how)
    return Match("province_only", row["province_code"], row["province"], "province", how)


def _home(row: dict) -> bool:
    return row["region_code"].zfill(2) == REGION


@lru_cache(maxsize=2000)
def buyer_area(buyer: str, national: frozenset[str]) -> tuple[Match | None, tuple[str, ...]]:
    """(its own commune or None, the provinces it covers). No province = anywhere in Morocco."""
    path, _, name = buyer.partition(" - ")
    codes, flat = [c.strip() for c in path.split("/")], _flat(name)
    if codes[-1] in national or flat.startswith("fondation"):
        return None, ()
    home = [r for r in _rows() if _home(r)]
    branch = [r for r in home if _flat(r["province"]) in _BRANCH.get(codes[0], ())]
    if branch and not re.search(r"\b(province|provincial|prefecture|region|cooperation|sdr)\b", flat):
        key = re.sub(r"\b(commune|municipalite|arrondissement|cr|urbaine|rurale|territoriale)\b", " ", flat)
        for rows in ([r for r in branch if r["kind"] == "arrondissement"] if "arrondissement" in flat else branch,):
            found, how = _lookup(place_key(key), rows)
            if found:
                m = _pick(found, f"buyer's territory ({how})")
                return m, (_flat(_by_code()[m.code]["province"]),)
    named = _scan(flat, home)
    provinces = {_flat(_by_code()[c]["province"]) for c in named["communes"]} | named["provinces"]
    if "settat" in provinces and re.search(r"casablanca (?:et )?settat", flat):
        provinces = set()
    if "jorf lasfar" in flat:
        provinces = {"el jadida"}
    elif _WIDER.search(flat) and "port" not in flat.split():
        provinces = set()
    # "Prefecture d'arrondissement de Hay Hassani": its territory is part of Casablanca, known by name.
    parts = [c for c in named["communes"] if _by_code()[c]["kind"] != "commune"]
    if provinces == {"casablanca"} and parts and "sidi othmane hay hassani" not in flat:
        above = [r for r in home if r["kind"] == "prefecture_arrondissements"
                 and (r["code"] in parts or r["code"] in {_by_code()[c]["parent_code"] for c in parts})]
        if len(above) == 1:
            return _pick(above, "buyer's territory"), ("casablanca",)
    return None, tuple(sorted(provinces)) or tuple(sorted({_flat(r["province"]) for r in home}))


def _scan(flat: str, rows: list[dict], everywhere: bool = False, near: tuple[str, ...] = ()) -> dict:
    """Commune codes and provinces named in `flat`, longest names first. `near`: provinces that settle a shared name.
    For a buyer of the region, only a province or a big city elsewhere counts as "away": rural names are too common."""
    codes = {r["code"] for r in rows}
    text, communes, provinces, towns, shared, away = f" {flat} ", [], set(), set(), [], False
    for region in _regions():
        away = away or (f" {region} " in text and region != "casablanca settat")
        text = text.replace(f" {region} ", " | ").replace(f" region {region} ", " | ")
    text = re.sub(r" casablanca (?:et )?settat ", " | ", text)
    text = text.replace(" jorf lasfar ", " el jadida ")     # the port area, not the commune of Jorf (Errachidia)
    known = _known()
    words = text.split()
    i = 0
    while i < len(words):
        for n in range(min(5, len(words) - i), 0, -1):
            name = " ".join(words[i:i + n])
            if name not in known and re.match(r"[بل]", name) and name[1:] in known:     # "in Bouznika", one word in Arabic
                name = name[1:]
            if name not in known or len(name) < 4:
                continue
            before = " ".join(words[max(0, i - 5):i]) + " "
            province = _provinces().get(name)
            here = [r for r in _names().get(name, []) if r["code"] in codes]
            other = [r for r in _names().get(name, []) if r["code"] not in codes]
            if province and not re.search(r"\b" + _TOWN + "$", before):
                if any(r["province_code"] == province["province_code"] for r in rows):
                    provinces.add(_flat(province["province"]))
                else:
                    away = True
            elif len({r["province_code"] for r in here}) == 1:
                r = min(here, key=lambda r: {"arrondissement": 0, "prefecture_arrondissements": 1}.get(r["kind"], 2))
                communes.append(r["code"])
            elif here:
                shared.append(here)
            elif other and (everywhere or any(int(r["population"] or 0) >= 100_000 for r in other)):
                away = True
            i += n - 1
            break
        i += 1
    for group in shared:        # a shared name counts when the row also names its province
        fit = [r for r in group if _flat(r["province"]) in (provinces or near)]
        if len(fit) == 1:
            communes.append(fit[0]["code"])
    return {"communes": list(dict.fromkeys(communes)), "provinces": provinces, "away": away}


def _read(text: str, rows: list[dict], everywhere: bool, how: str, near: tuple[str, ...] = ()) -> Match | None:
    """The place `text` names, or None when it names none."""
    found = _scan(_flat(text), rows, everywhere, near)
    by_code = _by_code()
    communes = found["communes"]
    # A city named next to one of its own parts adds nothing.
    parts = [c for c in communes if by_code[c]["kind"] != "commune"]
    if parts:
        communes = [c for c in communes if c != _CASABLANCA]
        parents = {by_code[c]["parent_code"] for c in communes}
        communes = [c for c in communes if c not in parents]
    beyond = found["provinces"] - {_flat(by_code[c]["province"]) for c in communes}
    if len(communes) == 1 and not beyond and not found["away"]:
        r = by_code[communes[0]]
        if not _home(r):
            return Match("outside_region", how=r["region"])
        return Match("commune", r["code"], r["name"], r["kind"], how)
    provinces = found["provinces"] | {_flat(by_code[c]["province"]) for c in communes}
    if len(provinces) == 1 and not found["away"]:
        r = _provinces()[next(iter(provinces))]
        if not _home(r):
            return Match("outside_region", how=r["region"])
        return _province(r, how if not communes else f"{how}, several communes")
    if provinces:
        if not any(_home(_provinces()[p]) for p in provinces):
            return Match("outside_region")
        return Match("multi_place", how=how)
    return Match("outside_region", how=how) if found["away"] else None


def town_in_title(title: str, provinces: list[str]) -> Match | None:
    """The one town of the region that a notice's title gives as the site: "à X", "commune de X", "centre X"."""
    flat, near = _flat(title), tuple(_flat(p) for p in provinces)
    if "region centre" in flat:      # an office's area, not a site
        return None
    m = _read(title, [r for r in _rows() if _home(r)], False, "town named in the title", near if len(near) == 1 else ())
    if not m or m.outcome != "commune" or re.search(r"\blot (?:n )?0?2\b", flat):     # lots can be in different towns
        return None
    return m if re.search(r"\b(?:" + _TOWN + r"|a )" + re.escape(_flat(m.name)) + r"\b", flat) else None


def plan_place(buyer: str, place: str | None, section: str | None, obj: str, national: frozenset[str]) -> Match:
    own, provinces = buyer_area(buyer, national)
    texts = [(place, "place"), (section, "project"), (obj, "object")]
    if own:
        if own.code == _CASABLANCA or own.kind == "prefecture_arrondissements":
            parts = [r for r in _rows() if r["kind"] == "arrondissement"
                     and own.code in (_CASABLANCA, r["parent_code"])]
            for text, how in texts:
                named = _scan(_flat(text or ""), parts)["communes"]
                if len(named) == 1:
                    return _pick([_by_code()[named[0]]], f"arrondissement in the {how}")
                if named:
                    break
        return own
    rows = [r for r in _rows() if not provinces or _home(r)]    # a province's service can work next door
    best, office = None, False
    if "region centre casablanca" in _flat(place or ""):     # ONEE's regional office: the works are anywhere in its area
        office, texts = True, texts[1:]
    for text, how in texts:
        if not text:
            continue
        if how == "place" and "AEROPORTS" in buyer:
            text = f"aeroport {text}"
        found = _read(text, rows, not provinces, how, provinces if len(provinces) == 1 else ())
        site = _facility(text, buyer, set())        # "Grand Stade de Casablanca" is not in Casablanca
        if site and not (found and found.outcome == "outside_region") and (
                not best or best.code == _by_code()[site.code]["province_code"]):
            return site
        if not found or (provinces and how == "object" and found.outcome == "outside_region"):
            continue
        if found.outcome == "commune":      # must agree with the province already read from a better place
            if best is None or best.outcome == "multi_place" or _by_code()[found.code]["province_code"] == best.code:
                return found
        best = best or found
        if best.outcome == "outside_region":
            return best
    if best:
        return best
    if office:
        return Match("region", how="regional office")
    if len(provinces) == 1:
        return _province(_provinces()[provinces[0]], "buyer's area")
    return Match("region", how="buyer's area") if provinces else Match("national")
