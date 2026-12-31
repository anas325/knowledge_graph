"""
What kind of works a title is about: one or more of the nine types in seed/sectors.csv.

Words of the title only, French and Arabic; no LLM. A title that says nothing known gets no type, never a guess. The words
that matched are kept, so every type can be traced and a wrong one fixed here.
"""

import csv
import re
from pathlib import Path

from common.names import normalize_name

SECTORS = [r["sector"] for r in csv.DictReader((Path(__file__).parents[1] / "seed" / "sectors.csv").open(encoding="utf-8"))]

# Matched on normalize_name(title): lower case, no accents.
WORDS = {
    "roads": r"""
        \broutes?\b | routier | \bpistes?\b(?!\ (?:en\ sable|des\ courses|de\ course|d.atterr)) | \bvoies?\b(?!\ ferree) | voirie
        | (?<!rez.de.)chaussee | trottoir | carrefour | giratoire | \b(?:rn|rp|rr|cr)\ ?\d | tremie | \bponts?\b | dalot
        | ouvrages?\ d\ ?.?art | ouvrage\ de\ franchissement | autorout | bicouche | enrobe | signalisation
        | revetement\ (?:des\ )?(?:rue|ruelle) | \bpavage | parkings?\b | ralentisseur | passages?\ souterrain | gare\ de\ taxi
        | طرق | الطريق | مسالك | مسلك | رصف | ازق | قنطر | شوارع | الشارع""",
    "buildings": r"""
        batiments?\b | \bsieges?\b(?!\ des\ gradins) | logements?\b | administrati | bureaux?\b | annexe | \bvilla | \blocaux\b | immeuble
        | \bsouks?\b | marches?\ (?:de|couvert|municip|commun|hebdo) | \bmarche\ (?!cadre|n|public|unique|reconduct|a\b|au\b)\w | abattoir | mosquee
        | cimetiere | cloture | fourriere | tribunal | commissariat | caserne | prison | postes?\ de\ commandement | maison\ communale
        | facades | \bdistrict | ascenseur | constructions?\ menac | artisan | entrepot | \bfoyer\ (?:fem|de|d) | station\ regionale
        | centre\ (?:social|multidisc|d.accueil|d.estivage|national\ d.estivage|de\ conseil)
        | بناي | مباني | مقر | سوق | مقابر | مقبر | سور | اسوار | مسكن | سكن | دار\ الجماع | محاكم | محكم | مجزر | المركز\ الاجتماعي | قضاء\ الاسر""",
    "sport_culture": r"""
        sport | \bstades?\b | terrains?\ de\ (?:proximite|foot|jeu) | piscine | omnisport | \bcultur | theatre | musee | gazon\ synth
        | hippodrome | equestre | salle\ couverte | maison\ des\ jeunes | dedies\ aux\ jeunes | dar\ chabab | football | mediatheque
        | bibliotheque | رياضي | ملعب | ملاعب | القرب | ثقاف | مسبح | دار\ الشباب""",
    "water": r"""
        \beaux?\b | assainiss | potable | \bpuits?\b | forages?\b | conduites?\b | barrage | irrigation | hydraul | bornes?\ fontaine
        | \baep\b | \bstep\b | inondation | \boued\b(?=\ .*protection) | adduction | \begouts?\b | pompage | anti\ ?belier | daourat
        | sanitaire\w*\ publi | seguia | chloration | javellis | epuration
        | الماء | مياه | \bابار\b | \bبئر\b | تطهير | الصرف\ الصحي | صهريج | نافورات | خزانات\ مائي""",
    "energy": r"""
        electri | eclairage | poteaux | solaire | photovolt | \bbt\b | \bmt\b | \b\d{2,3}\ ?kv\b | turbine | centrale\ (?:tag|thermique)
        | electrogene | \bposte\ (?:source|\d) | raccordement | كهرب | انار[هة]""",
    "public_space": r"""
        espaces?\ verts? | jardins?\b | \bparcs?\b | \bzoo\b | places?\ publi | corniche | (?<!bouznika.)plages?\b | paysag
        | espaces?\ (?:publi|de\ jeu|jardin) | plantation | arrosage | mise\ a\ niveau\ urbain | quartiers?\ sous | amenagement\ urbain
        | restructuration\ des\ (?:quartier|douar)
        | amenagement\ du\ centre\ (?!de\ |d.|artisan|cultur|commerc|soci|sport|national|federal|region)
        | حدائق | حديق | خضراء | ساح[هة] | غرس | رياض(?!ي)""",
    "transport_hubs": r"""
        \bports?\ (?!de\ signal) | portuaire | \bquais?\b | \bdigues?\b | aeroport | aeronaut | aerien | voie\ ferree | ferroviaire
        | \bgares?\b(?!\ de\ taxi|\ routier) | balisage | مطار | ميناء""",
    "health": r"""
        hopita | hospital | \bsante\b(?!\ et\ de\ la\ protection) | \bchu\b | dispensaire | clinique | \bcsu\b | urgences | pharmacie
        | maxillo | psychiatr | traitements\ dentaires | service\ (?:de|des)\ (?:chirurg|pediat|radiolog|reanim) | مستشف | (?<!الصرف\ ال)صحي""",
    "education": r"""
        \becoles?\b | scolaire | \blycees?\b | colleg | facult | universit(?!aire\ (?:ibn\ roch|de\ consult)) | enseignement | \bofppt\b
        | \bensam\b | \bcrmef | formation\ professionnelle | salles?\ de\ classe | classes?\ prescol | secondaire\ (?:qualif|colleg)
        | \binternat | creche | institut | مدرس | تعليم | الاولي""",
}
RULES = {s: re.compile(WORDS[s], re.VERBOSE) for s in SECTORS}

# A title that opens on a track or road: what follows says where it goes ("piste reliant l'ecole et le cimetiere").
OPENS_ON_ROAD = re.compile(r"^\W*(?:\S+ ){0,9}?(?:pistes?|routes?|voies?(?! ferree)|voirie|chemins?|المسالك|مسلك|المسلك|مسالك|طريق)\b")
TRACK = re.compile("pist|مسلك|مسالك")
ALONG_ROAD = {"water": re.compile("assainiss|eau potable"), "energy": re.compile("eclairage"),
              "public_space": re.compile("paysag|espaces? vert|plantation")}


def work_types(title: str | None) -> dict[str, str]:
    """{type: word that matched}, in the order of seed/sectors.csv; empty when no word is known."""
    text = normalize_name(title or "")
    found = {s: m[0].strip() for s, rule in RULES.items() if (m := rule.search(text))}
    if "roads" in found and (m := OPENS_ON_ROAD.search(text)):
        head = m[0]
        # Works done along a road keep their type; tracks only keep planting, as wells and pipes there are landmarks.
        keep = {s for s, along in ALONG_ROAD.items() if along.search(text) and (s == "public_space" or not TRACK.search(head))}
        found = {s: w for s, w in found.items() if s == "roads" or s in keep or RULES[s].search(head)}
    if "hospitalo" in text:
        found.pop("education", None)
    return found


def type_rows(tenders: list[tuple], open_notices: list[tuple], planned: list[tuple], openings: list[tuple]) -> list[tuple]:
    """silver.work_types rows for awards, open notices, usable planned works and bid openings."""
    titles = [("award", t[0], t[3]) for t in tenders] + [("open", o[0], o[3]) for o in open_notices]
    titles += [("planned", p[0], p[3]) for p in planned if p[5] is None and p[6] in ("travaux", None)]
    titles += [("opening", o[0], o[3]) for o in openings]
    return [(kind, key, s, word) for kind, key, title in titles for s, word in work_types(title).items()]


def report(conn) -> None:
    q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    print("\n=== Types of works ===")
    counts = {(s, k): n for s, k, n in q("SELECT sector, kind, count(*) FROM silver.work_types GROUP BY 1, 2")}
    print(f"  {'':22}{'awards':>8}{'open':>8}{'planned':>9}{'openings':>10}")
    for s in SECTORS:
        print(f"  {s:22}{counts.get((s, 'award'), 0):8}{counts.get((s, 'open'), 0):8}{counts.get((s, 'planned'), 0):9}{counts.get((s, 'opening'), 0):10}")
    totals = dict(q("""SELECT 'award', count(*) FROM silver.tenders UNION ALL SELECT 'open', count(*) FROM silver.open_notices
                       UNION ALL SELECT 'opening', count(*) FROM silver.openings
                       UNION ALL SELECT 'planned', count(*) FROM silver.planned_contracts
                       WHERE issue IS NULL AND (category = 'travaux' OR category IS NULL)"""))
    for kind, typed, several in q("""SELECT kind, count(*), count(*) FILTER (WHERE n > 1)
            FROM (SELECT kind, item_key, count(*) n FROM silver.work_types GROUP BY 1, 2) x GROUP BY 1 ORDER BY 1"""):
        print(f"  {kind}: {typed} of {totals[kind]} have a type ({typed / totals[kind]:.0%}), {several} have several")
