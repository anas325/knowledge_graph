"""
HTTP client for marchespublics.gov.ma (PHP PRADO application).

Search and paging are PRADO postbacks: the form's hidden state (PRADO_PAGESTATE) is
posted back with PRADO_POSTBACK_TARGET naming the control that was "clicked".
Detail pages and notice files are plain GET URLs.

Politeness: one request at a time, a fixed delay before each, an honest User-Agent.
If the portal blocks us (WAF page or 403) or is closed (503), we stop: no retries
with other headers, proxies or any other way around the block.
"""

import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Iterator
from urllib.parse import parse_qs, unquote, urlparse

import requests
from bs4 import BeautifulSoup

_ADV = "ctl0$CONTENU_PAGE$AdvancedSearch$"
_RES = "ctl0$CONTENU_PAGE$resultSearch$"
_SEARCH_PAGE = "entreprise.EntrepriseAdvancedSearch&AllAnn"
_OPEN_PAGE = "entreprise.EntrepriseAdvancedSearch&searchAnnCons"   # consultations; honours the deadline filter
_PLANS_PAGE = "entreprise.ListePPs"
_PP = "ctl0$CONTENU_PAGE$"


class PortalBlocked(RuntimeError):
    """The portal refused us (firewall) or is closed. Stop the run."""


@dataclass
class SearchPage:
    total: int | None
    html: str


class Portal:
    def __init__(self, cfg: dict):
        self.base = cfg["base_url"]
        self.delay = cfg.get("delay_seconds", 3)
        self.timeout = cfg.get("request_timeout", 60)
        self.attempts = cfg.get("attempts", 3)      # 1 = report a dropped connection at once
        self.page_size = str(cfg.get("page_size", 50))
        self.session = requests.Session()
        self.session.headers["User-Agent"] = cfg["user_agent"]

    # --- low level -----------------------------------------------------------

    def _request(self, method: str, url: str, **kw) -> requests.Response:
        # Retry only broken transfers (dropped connection, truncated body, timeout).
        for attempt in range(self.attempts):
            time.sleep(self.delay * (1 + 3 * attempt))
            try:
                r = self.session.request(method, url, timeout=self.timeout, **kw)
                break
            except (requests.ConnectionError, requests.Timeout,
                    requests.exceptions.ChunkedEncodingError):
                if attempt == self.attempts - 1:
                    raise
        if r.status_code == 403 or (
            "text/html" in r.headers.get("content-type", "") and "Accès refusé" in r.text
        ):
            raise PortalBlocked(f"blocked by the portal firewall ({r.status_code}) on {url}")
        if r.status_code == 503:
            raise PortalBlocked("portal unavailable (503); it is open daily 07:30-midnight")
        r.raise_for_status()
        return r

    def _url(self, page: str) -> str:
        return f"{self.base}?page={page}"

    # --- search --------------------------------------------------------------

    def search(self, announce_type: int, category: int,
               place_ids: list[int]) -> Iterator[SearchPage]:
        """Run the advanced search and yield every result page, newest first.

        The form's date fields are ignored by the portal for announcements (checked
        2026-12-22): results cover everything still on display, so filter by the
        detail page's "Date de mise en ligne" instead.
        """
        yield from self._search(_SEARCH_PAGE, announce_type, category, place_ids, {})

    def search_open(self, category: int, place_ids: list[int], today: date) -> Iterator[SearchPage]:
        """Consultations still open: bid deadline from `today` on, latest deadline first.

        On this page dateMiseEnLigneStart/End are the bid deadline (despite the name) and
        ...CalculeStart/End the publication date, cleared here (checked 2026-12-23).
        """
        yield from self._search(_OPEN_PAGE, 3, category, place_ids, {
            _ADV + "dateMiseEnLigneStart": f"{today:%d/%m/%Y}",
            _ADV + "dateMiseEnLigneEnd": f"31/12/{today.year + 2}",
            _ADV + "dateMiseEnLigneCalculeStart": "",
            _ADV + "dateMiseEnLigneCalculeEnd": "",
        })

    def _search(self, page: str, announce_type: int, category: int, place_ids: list[int],
                extra: dict) -> Iterator[SearchPage]:
        url = self._url(page)
        r = self._request("GET", url)
        data = _form_fields(r.text, hidden_only=False)
        data = {k: v for k, v in data.items() if not re.search(r"bandeau|menuGauche", k)}
        data.update({
            _ADV + "annonceType": str(announce_type),
            _ADV + "categorie": str(category),
            _ADV + "idsSelectedGeoN2": "," + ",".join(str(i) for i in place_ids),
            _ADV + "numSelectedGeoN2": str(len(place_ids)),
            _ADV + "lancerRecherche": "Lancer la recherche",
            "PRADO_POSTBACK_TARGET": _ADV + "lancerRecherche",
            **extra,
        })
        r = self._request("POST", url, data=data)

        # Switch to the largest page size.
        r = self._postback(url, r.text, _RES + "listePageSizeTop",
                           {_RES + "listePageSizeTop": self.page_size})
        total = _result_count(r.text)
        yield SearchPage(total, r.text)

        pages = -(-total // int(self.page_size)) if total else 1
        for _ in range(1, pages):
            r = self._postback(url, r.text, _RES + "PagerTop$ctl2")  # "next page"
            yield SearchPage(total, r.text)

    def _postback(self, url: str, html: str, target: str,
                  extra: dict | None = None) -> requests.Response:
        data = _form_fields(html, hidden_only=True)
        data["PRADO_POSTBACK_TARGET"] = target
        data.update(extra or {})
        return self._request("POST", url, data=data)

    # --- buyers' multi-year plans (programmes prévisionnels) --------------------

    def plans(self, year: int) -> str | None:
        """Every plan listed for `year`, whole country, on one page (the form has no region filter).

        None when the form does not offer that year: the portal would answer with every plan since 2015 (17 MB)."""
        url = self._url(_PLANS_PAGE)
        form = self._request("GET", url).text
        if not re.search(rf'<option [^>]*value="{year}"', form):
            return None
        data = _form_fields(form, hidden_only=False)
        data = {k: v for k, v in data.items() if not re.search(r"bandeau|menuGauche", k)}
        data.update({
            _PP + "anneePP": str(year),
            _PP + "ctl4": "Lancer la recherche",
            "PRADO_POSTBACK_TARGET": _PP + "ctl4",
        })
        return self._request("POST", url, data=data).text

    def plan_file(self, org: str, plan_id: str) -> tuple[bytes, str | None]:
        r = self._request("GET", self._url(f"commun.PopupListePPsDownloadFile&id={plan_id}&org={org}"))
        return r.content, _filename(r.headers.get("content-disposition", ""))

    # --- details and files ---------------------------------------------------

    def detail(self, org: str, ref: str) -> str:
        url = self._url(
            f"entreprise.EntrepriseDetailsConsultation&refConsultation={ref}&orgAcronyme={org}&retraits"
        )
        return self._request("GET", url).text

    def popup(self, path: str) -> str:
        """A popup linked from a detail page, e.g. the list of lots ("index.php?page=...")."""
        return self._request("GET", self.base + "?" + path.split("?", 1)[1]).text

    def document(self, org: str, ref: str, id_avis: str) -> tuple[bytes, str | None]:
        url = self._url(
            f"entreprise.EntrepriseDownloadAvisJAL&refConsultation={ref}"
            f"&orgAcronyme={org}&idAvis={id_avis}"
        )
        r = self._request("GET", url)
        return r.content, _filename(r.headers.get("content-disposition", ""))


# --- helpers -------------------------------------------------------------------

def _form_fields(html: str, hidden_only: bool) -> dict[str, str]:
    """Field values a browser would submit for the page's form (no buttons)."""
    form = BeautifulSoup(html, "html.parser").find("form")
    data: dict[str, str] = {}
    for el in form.find_all(["input", "select", "textarea"]):
        name = el.get("name")
        kind = el.get("type", "")
        if not name or kind in ("submit", "reset", "button", "image"):
            continue
        if kind in ("radio", "checkbox"):
            if hidden_only or not el.has_attr("checked"):
                continue
            data[name] = el.get("value", "on")
        elif el.name == "select":
            opt = el.find("option", selected=True) or el.find("option")
            if opt is not None:  # a browser sends nothing for an empty select
                data[name] = opt.get("value", opt.text)
        elif el.name == "textarea":
            # HTML drops a newline right after <textarea>; BeautifulSoup keeps it.
            text = el.text
            data[name] = text[1:] if text.startswith("\n") else text
        elif not hidden_only or kind == "hidden" or name.startswith(_RES):
            data[name] = el.get("value", "")
    return data


def _result_count(html: str) -> int | None:
    text = BeautifulSoup(html, "html.parser").get_text(" ")
    m = re.search(r"Nombre de résultats\s*:\s*(\d+)", text)
    return int(m.group(1)) if m else None


def _filename(disposition: str) -> str | None:
    m = re.search(r'filename="?([^";]+)', disposition)
    if not m:
        return None
    name = m.group(1)
    try:  # the portal sends UTF-8 bytes in a latin-1 header
        return unquote(name.encode("latin-1").decode("utf-8"))
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def notice_key(url: str) -> tuple[str, str] | None:
    """(org_acronyme, ref_consultation) from a portal detail URL."""
    q = parse_qs(urlparse(url.replace("&amp;", "&")).query)
    if "refConsultation" in q and "orgAcronyme" in q:
        return q["orgAcronyme"][0], q["refConsultation"][0]
    return None
