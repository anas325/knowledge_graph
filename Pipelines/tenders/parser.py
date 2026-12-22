"""
Parsers for marchespublics.gov.ma pages. They read the raw HTML stored in
tender_notices_raw, so they can be re-run without fetching again.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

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
    places: str             # lieu(x) d'exécution, as shown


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
            places=_text(lieu),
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
