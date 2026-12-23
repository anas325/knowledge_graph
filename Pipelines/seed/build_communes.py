"""Build seed/communes.csv from the HCP 2024 census "population légale" workbook.

Source: HCP, Population légale du Royaume du Maroc ... selon les résultats du RGPH 2024
(https://www.hcp.ma/Population-legale-du-Royaume-du-Maroc-repartie-par-regions-provinces-et-prefectures-et-communes-selon-les-resultats-du_a3974.html),
Excel file https://www.hcp.ma/file/242341/.

The workbook lists regions, provinces/prefectures, cercles, communes, arrondissements and
"dont le centre urbain" lines, each with its HCP geographic code. It repeats the region and
province totals (all, urban, rural) before the detail, so rows are kept once per code.

Kept as seed rows: communes, préfectures d'arrondissements and arrondissements (the places
tender notices name), each with its province and region. Cercles and urban centres are
skipped: they are not local governments.

Usage: uv run python -m seed.build_communes <population_legale.xlsx>
"""

import argparse
import csv
import hashlib
import re
from pathlib import Path

import openpyxl

from common.names import normalize_name

OUT = Path(__file__).parent / "communes.csv"
SOURCE_URL = "https://www.hcp.ma/file/242341/"
CENSUS_YEAR = 2024
FIELDS = ["code", "name", "name_ar", "kind", "parent_code", "province_code", "province",
          "region_code", "region", "population", "moroccans", "foreigners", "households", "census_year"]

_PREFIX = re.compile(
    r"^(?:Commune|Arrondissement|Préfecture d'arrondissements?|Province|Préfecture|Région)"
    # Articles must be whole words: "Commune de Laamria" keeps "Laamria" (not "amria").
    r"(?: de la(?=\s)| de l['’]| des(?=\s)| du(?=\s)| de(?=\s)| d['’])?\s*", re.I)


def _kind(name: str) -> str | None:
    n = name.lower()
    if n.startswith("région"):
        return "region"
    if n.startswith("préfecture d'arrondissement"):
        return "prefecture_arrondissements"
    if n.startswith(("province", "préfecture")):
        return "province"
    if n.startswith("commune"):
        return "commune"
    if n.startswith("arrondissement"):
        return "arrondissement"
    return None   # cercles, "dont le centre urbain ..."


def short_name(name: str) -> str:
    """'Commune de Sidi Moussa Ben Ali' -> 'Sidi Moussa Ben Ali'; 'Arrondissement d'Aïn Chock' -> 'Aïn Chock'."""
    return _PREFIX.sub("", name.strip()).strip()


def build(xlsx: Path) -> list[dict]:
    ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True).active
    region = province = city = pref = None
    seen: set[str] = set()
    out = []
    for row in ws.iter_rows(values_only=True):
        name, moroccans, foreigners, population, households, name_ar, code = row[:7]
        if not name or code is None or "(milieu" in str(name):
            continue
        name, code = str(name).strip(), str(code).strip()
        kind = _kind(name)
        if kind == "region":
            region, province, city, pref = (code, short_name(name)), None, None, None
            continue
        if kind == "province":
            province, city, pref = (code, short_name(name)), None, None
            continue
        if kind is None or code in seen or not (region and province):
            continue
        seen.add(code)
        parent = None
        if kind == "commune":
            pref = None
            # Big cities: the commune is followed by its préfectures d'arrondissements and arrondissements.
            city = code
        elif kind == "prefecture_arrondissements":
            parent, pref = city, code
        else:   # arrondissement
            parent = pref or city
        out.append({
            "code": code, "name": short_name(name), "name_ar": (name_ar or "").strip(), "kind": kind,
            "parent_code": parent or "", "province_code": province[0], "province": province[1],
            "region_code": region[0], "region": region[1], "population": population,
            "moroccans": moroccans, "foreigners": foreigners, "households": households,
            "census_year": CENSUS_YEAR,
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("xlsx", type=Path)
    args = ap.parse_args()
    rows = build(args.xlsx)
    keys = [normalize_name(r["name"]) for r in rows]
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    sha = hashlib.sha256(args.xlsx.read_bytes()).hexdigest()
    kinds = {k: sum(r["kind"] == k for r in rows) for k in ("commune", "prefecture_arrondissements", "arrondissement")}
    print(f"{len(rows)} rows -> {OUT} {kinds}; {len(keys) - len(set(keys))} repeated names; source sha256 {sha[:16]}")


if __name__ == "__main__":
    main()
