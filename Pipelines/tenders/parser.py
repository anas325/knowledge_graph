"""
Parsers for marchespublics.gov.ma pages. They read the raw HTML stored in
tender_notices_raw, so they can be re-run without fetching again.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from html import unescape

from bs4 import BeautifulSoup, Tag

from .portal import notice_key


def _text(el: Tag | None) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ")).strip() if el else ""


@dataclass
class ListCard:
    org_acronyme: str
    ref_consultation: str
    html: str
    procedure: str          # e.g. "Appel d'offres ouvert"
    reference: str          # buyer's own reference, e.g. 678/2026/VOIRIES/DIVERS/L3
    objet: str
    detail: str             # free text the buyer adds ("RESULTAT DEFINITIF", ...)
    buyer: str
    places: str             # lieu(x) d'exécution, older labels given their current name


# Older place labels of our region (codes in config/tenders.yaml) -> the portal's current name.
# The spelling is the portal's. The old Casablanca prefectures no longer exist as such.
_OLD_PLACES = {
    "province d'el jadida": "EL JADIDA",
    "province de settat": "SETTAT",
    "province de benslimane": "BENSLIMANE",
    "province de berrechid": "BERRECHID",
    "sidi bennour": "SIDI BENNOUR",
    "préfecture de mohammadia": "MOHAMMADIA",
    "préfecture d'ain chok hay hassani": "CASABLANCA",
    "wialaya de casablanca anfa": "CASABLANCA",
    "préfecture d'ain sebaa hay mohmmedi": "CASABLANCA",
}


def _current_places(shown: str) -> str:
    parts = [p.strip() for p in shown.split(",")]
    return ", ".join(dict.fromkeys(_OLD_PLACES.get(p.lower().replace("’", "'"), p) for p in parts))


def parse_list_page(html: str) -> list[ListCard]:
    soup = BeautifulSoup(html, "html.parser")
    cards = []
    for ref_span in soup.find_all("span", id=re.compile(r"tableauResultSearch_ctl\d+_referencem$")):
        box = ref_span.find_parent("div", onclick=re.compile("refConsultation"))
        if box is None:
            continue
        key = notice_key(re.search(r'location\.href="([^"]+)"', box["onclick"]).group(1))
        if key is None:
            continue
        # The download links sit right after the clickable box; keep both.
        share = box.find_next_sibling("span")
        html_card = str(box) + (str(share) if share else "")
        proc = box.select_one("span.verticalText span[title]")
        objet = box.select_one("div.p-objet")
        info = box.find("div", id=re.compile(r"_infosObjet$"))
        buyer = box.select_one("div.title")
        lieu = box.find("div", id=re.compile(r"_infosLieuExecution$"))
        cards.append(ListCard(
            org_acronyme=key[0],
            ref_consultation=key[1],
            html=html_card,
            procedure=proc["title"] if proc else "",
            reference=_text(ref_span),
            objet=re.sub(r"^Objet\s*:\s*", "", _text(objet)),
            detail=_text(info),
            buyer=re.sub(r"^Acheteur public\s*:\s*", "", _text(buyer)),
            places=_current_places(_text(lieu)),
        ))
    return cards


@dataclass
class DocumentLink:
    id_avis: str
    label: str
    size: str


@dataclass
class Detail:
    reference: str
    objet: str
    published_at: datetime | None    # "Date de mise en ligne"
    documents: list[DocumentLink] = field(default_factory=list)


_MONTHS = {
    "jan": 1, "janv": 1, "feb": 2, "fev": 2, "fév": 2, "févr": 2, "mar": 3, "mars": 3,
    "apr": 4, "avr": 4, "may": 5, "mai": 5, "jun": 6, "juin": 6, "jul": 7, "juil": 7,
    "aug": 8, "aou": 8, "aoû": 8, "août": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12, "déc": 12,
}


def parse_portal_date(s: str) -> datetime | None:
    """'Mar 22 Dec 2026 16:03' -> datetime (portal local time, naive)."""
    m = re.search(r"(\d{1,2})\s+([A-Za-zéûÉÛ]+)\.?\s+(\d{4})(?:\s+(\d{1,2}):(\d{2}))?", s)
    if not m:
        return None
    month = _MONTHS.get(m.group(2).lower().rstrip("."))
    if not month:
        return None
    return datetime(int(m.group(3)), month, int(m.group(1)),
                    int(m.group(4) or 0), int(m.group(5) or 0))


def _labelled(text: str, label: str) -> str:
    m = re.search(rf"{label}\s*:\s*(.+?)\s{{2,}}", text)
    return m.group(1).strip() if m else ""


def parse_detail(html: str) -> Detail:
    soup = BeautifulSoup(html, "html.parser")
    # Keep line structure so each label's value can be read up to the next gap.
    text = re.sub(r"[ \t]+", " ", soup.get_text("  "))
    docs = []
    for a in soup.find_all("a", href=re.compile(r"EntrepriseDownloadAvisJAL.*idAvis=\d+")):
        id_avis = re.search(r"idAvis=(\d+)", a["href"]).group(1)
        if any(d.id_avis == id_avis for d in docs):
            continue
        docs.append(DocumentLink(id_avis, _text(a), (a.get("title") or "").strip(" -")))
    return Detail(
        reference=_labelled(text, "Référence"),
        objet=_labelled(text, "Objet"),
        published_at=parse_portal_date(_labelled(text, "Date de mise en ligne")),
        documents=docs,
    )


def detail_title(html: str) -> tuple[str, datetime | None]:
    """(whole title, date put online) of a detail page. Keeps titles written over several lines, which
    parse_detail cuts at the first line break; reads two elements only, so it is quick on many pages."""
    def field(name: str) -> str:
        m = re.search(rf'id="[^"]*ConsultationSummary_{name}">(.*?)</span>', html, re.S)
        return " ".join(unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()) if m else ""
    return field("objet"), parse_portal_date(field("dateMiseEnLigne"))


# --- open consultations and buyers' plans ----------------------------------------

@dataclass
class OpenFacts:
    """What the result card of an open consultation states (no OCR or LLM involved)."""
    deadline: datetime | None        # last moment to submit a bid (portal local time)
    estimate_mad: float | None       # buyer's estimate, tax included; None when split into lots or not given
    deposit_mad: float | None        # caution provisoire


def parse_mad(s: str) -> float | None:
    """'136 781 971,20' -> 136781971.2; empty, '-' or 0 -> None."""
    m = re.search(r"\d[\d\s\u202f\xa0]*(?:,\d+)?", s or "")
    value = float(re.sub(r"\s", "", m.group()).replace(",", ".")) if m else 0
    return value or None


def parse_open_card(card_html: str) -> OpenFacts:
    soup = BeautifulSoup(card_html, "html.parser")
    left = " ".join(_text(d) for d in soup.select("div.leftColumn div.limita"))
    deposit = soup.select_one("div.caution-provisoire span.estim-mad")
    return OpenFacts(
        deadline=parse_portal_date(left),
        estimate_mad=parse_mad(_text(soup.find("span", id=re.compile(r"_estimationLabel$")))),
        deposit_mad=parse_mad(_text(deposit)),
    )


def card_text(card_html: str) -> str:
    """The card's visible text: same text = same notice version (ids and layout ignored)."""
    return _text(BeautifulSoup(card_html, "html.parser"))


def small_firms(detail_html: str) -> bool | None:
    """The consultation page's yes/no "Réservé à la TPE et PME..." field; None when the page has none or leaves
    it blank, as result notices do. Fields are numbered per page, so it is found by its title."""
    title = re.search(r'id="([^"]+_ctl\d+)_titre">[^<]*TPE et PME', detail_html)
    if not title:
        return None
    value = re.search(rf'id="{title.group(1)}_labelReferentielRadio"[^>]*>\s*(Oui|Non)\s*<', detail_html)
    return value.group(1) == "Oui" if value else None


def lots_popup(detail_html: str) -> str | None:
    """Path of the lots popup, when the consultation is split into lots."""
    m = re.search(r"popUp\('(index\.php\?page=commun\.PopUpDetailLots[^']+)'", detail_html)
    return m.group(1).replace("&amp;", "&") if m else None


@dataclass
class OpenLot:
    title: str
    category: str
    estimate_mad: float | None


def parse_lots(lots_html: str) -> list[OpenLot]:
    text = _text(BeautifulSoup(lots_html, "html.parser"))
    lots = []
    for part in re.split(r"(?=\bLot \d+ : )", text)[1:]:
        m = re.match(r"Lot \d+ : (.*?) Catégorie : (\w+)", part)
        if not m:
            continue
        est = re.search(r"Estimation \(en Dhs TTC\) : ([\d\s,]+)", part)
        lots.append(OpenLot(m.group(1), m.group(2), parse_mad(est.group(1)) if est else None))
    return lots


@dataclass
class PlanEntry:
    org_acronyme: str
    plan_id: str
    year: int
    file_name: str                  # as listed (the portal cuts long names)
    buyer: str                      # e.g. "RCO / CUS - Commune urbaine de SETTAT"
    published_at: datetime | None
    size_mb: float                  # as listed, 0 when not given
    html: str


def parse_plan_list(html: str) -> list[PlanEntry]:
    out = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=re.compile("PopupListePPsDownloadFile")):
        key = re.search(r"id=(\d+)&org=(\w+)", a["href"])
        if not key:
            continue
        row = a.find_parent("tr")
        cell = lambda name: _text(row.find("td", headers=name))
        m = re.match(r"(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2})", cell("datePublication"))
        size = re.search(r"\(([\d,]+) (Ko|Mo)\)", cell("nomFichier"))
        out.append(PlanEntry(
            org_acronyme=key.group(2), plan_id=key.group(1), year=int(cell("annee")), file_name=_text(a),
            buyer=cell("PathService"), html=str(row),
            size_mb=float(size.group(1).replace(",", ".")) * (0.001 if size.group(2) == "Ko" else 1) if size else 0,
            published_at=datetime(*(int(m.group(i)) for i in (3, 2, 1, 4, 5))) if m else None))
    return out
