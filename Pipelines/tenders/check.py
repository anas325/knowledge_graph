"""
Check extracted awards against notices read by hand (docs/journal/2026-12-23-unseen-notices-readings.csv),
and list what changed between two prompt versions. Reads PostgreSQL only; no LLM calls.

Usage:
    cd Pipelines
    uv run python -m tenders.check                       # current prompt version
    uv run python -m tenders.check --version award-v8
    uv run python -m tenders.check --against award-v8    # also every difference from that version
"""

import argparse
import csv
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from common.names import normalize_name
from db import pg
from seed.match import Match, match_commune, place_key, skeleton
from tenders.extract import PROMPT_VERSION, _llm_cfg, settled_lots
from tenders.parser import parse_list_page

READINGS = Path(__file__).parents[2] / "docs" / "journal" / "2026-12-23-unseen-notices-readings.csv"


def load(version: str, model: str) -> dict[str, dict]:
    """Per notice: awarded lots as (amount, winner) and the matched place."""
    with pg.connect() as conn:
        rows = conn.execute(
            """
            SELECT n.ref_consultation, n.list_html, e.result,
                   (SELECT string_agg(t.text, E'\n\n') FROM tender_document_text_best t
                    JOIN tender_documents_raw d ON d.org_acronyme = t.org_acronyme AND d.id_avis = t.id_avis
                    WHERE d.org_acronyme = n.org_acronyme AND d.ref_consultation = n.ref_consultation)
            FROM tender_extractions e JOIN tender_notices_raw n USING (org_acronyme, ref_consultation)
            WHERE e.model = %s AND e.prompt_version = %s
            """, (model, version)).fetchall()
    out = {}
    for ref, list_html, r, text in rows:
        card = parse_list_page(f"<div>{list_html}</div>")[0]
        lots = [l for l in settled_lots(r) if l["outcome"] == "awarded"]
        out[ref] = {
            "lots": sorted((l["amount_mad"] or 0, l["winner"] or "") for l in lots),
            "grounded": bool(lots) and all(l["winner_grounded"] and l["amount_grounded"] for l in lots),
            "place": match_commune(r["locality"] if r["locality_grounded"] else None, card.places.split(","),
                                   f"{card.objet}\n{text or ''}", card.buyer, card.objet),
            "provinces": card.places.split(","),
        }
    return out


def name_key(name: str) -> str:
    """Letters and digits only; "Groupement" and "Sté" are not part of the comparison, "Société" is."""
    words = re.findall(r"[a-z0-9]+", normalize_name(name))
    return "".join(w for w in words if w not in ("groupement", "ste"))


def place_ok(expected: str, m: Match, provinces: list[str]) -> bool:
    if expected.startswith("none"):
        return m.code is None
    if m.code is None:
        return False
    for option in re.sub(r"\(.*?\)", "", expected).split(" or "):
        option = option.strip()
        if option.startswith("province "):
            if m.kind == "province" and skeleton(place_key(option[9:])) == skeleton(place_key(m.name)):
                return True
        elif m.kind != "province" and (skeleton(place_key(option)) == skeleton(place_key(m.name))
                                       or match_commune(option, provinces).code == m.code):
            return True
    return False


def against_readings(got: dict[str, dict]) -> None:
    with READINGS.open(encoding="utf-8") as f:
        truth = list(csv.DictReader(f))
    n = dict.fromkeys(("missing", "outcome", "awards", "amount", "winner", "place", "usable"), 0)
    for t in truth:
        ref, g = t["ref_consultation"], got.get(t["ref_consultation"])
        if g is None:
            n["missing"] += 1
            print(f"  {ref}: not extracted")
            continue
        names = t["winner"].split(";") if t["winner"] else []
        amounts = [float(a) for a in t["amount_mad"].split(";") if a]
        n["outcome"] += bool(names) == bool(g["lots"])
        if bool(names) != bool(g["lots"]):
            print(f"  {ref}: award expected: {bool(names)}, extracted: {g['lots']}")
        if not names:
            continue
        n["awards"] += 1
        want = sorted(zip(amounts, names))
        a = [x for x, _ in want] == [x for x, _ in g["lots"]]
        w = [name_key(x) for _, x in want] == [name_key(x) for _, x in g["lots"]] \
            and all(x.count("(") == x.count(")") for _, x in g["lots"])   # a stray mark is not clean
        p = place_ok(t["place"], g["place"], g["provinces"])
        n["amount"] += a
        n["winner"] += w
        n["place"] += p
        n["usable"] += a and g["grounded"] and g["place"].code is not None
        if not (a and w and p):
            print(f"  {ref}: " + "; ".join(
                f"{label} read {want_}, got {got_}" for ok, label, want_, got_ in (
                    (a, "amount", amounts, [x for x, _ in g["lots"]]),
                    (w, "winner", names, [x for _, x in g["lots"]]),
                    (p, "place", t["place"], f"{g['place'].kind} {g['place'].name} ({g['place'].how})")) if not ok))
    done = len(truth) - n["missing"]
    print(f"Hand-read notices: {done}/{len(truth)} extracted")
    print(f"  award or no award right: {n['outcome']}/{done}")
    for key, label in (("amount", "amounts right"), ("winner", "winner names clean"),
                       ("place", "place as read"), ("usable", "usable winner + amount + place")):
        print(f"  {label}: {n[key]}/{n['awards']}")


def differences(old: dict[str, dict], new: dict[str, dict]) -> None:
    both = sorted(old.keys() & new.keys())
    changed = 0
    for ref in both:
        o, g = old[ref], new[ref]
        parts = []
        if o["lots"] != g["lots"]:
            parts.append(f"lots {o['lots']} -> {g['lots']}")
        if o["place"].code != g["place"].code or o["place"].outcome != g["place"].outcome:
            parts.append(f"place {o['place'].outcome} {o['place'].name} -> {g['place'].outcome} "
                         f"{g['place'].name} ({g['place'].how})")
        if o["grounded"] != g["grounded"]:
            parts.append(f"winner and amount grounded {o['grounded']} -> {g['grounded']}")
        if parts:
            changed += 1
            print(f"  {ref}: " + "; ".join(parts))
    print(f"{changed} of {len(both)} notices differ")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=PROMPT_VERSION)
    ap.add_argument("--against", default=None, help="another prompt version to list differences from")
    ap.add_argument("--model", default=None)
    args = ap.parse_args()
    model = _llm_cfg(args.model)["model"]
    current = load(args.version, model)
    print(f"=== {args.version} against the hand readings ===")
    against_readings(current)
    if args.against:
        print(f"=== {args.against} -> {args.version} ===")
        differences(load(args.against, model), current)
