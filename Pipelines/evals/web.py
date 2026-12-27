"""
The two web tools of the eval: search (Yahoo through ddgs, no key) and open a page.

A page is opened only on a public address: the local graph, database and monitor must stay out of reach, or the web setup would
not be a web setup. Blocked hosts include the repository that holds the answer key.
"""

import io
import ipaddress
import re
import socket
import time
from urllib.parse import urljoin, urlsplit

import pypdfium2 as pdfium
import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from ddgs.exceptions import DDGSException

TOOLS = [
    {"type": "function", "function": {
        "name": "web_search", "description": "Search the web. Returns titles, addresses and short extracts. Open a page before relying on it.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "open_page", "description": "Read the text of a web page or PDF. Long pages come in parts: pass start to read on.",
        "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "start": {"type": "integer", "default": 0}},
                       "required": ["url"]}}},
]
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; research-eval/0.1)", "Accept-Language": "fr,en;q=0.8"}
MAX_BYTES = 15_000_000


_last_search = 0.0


def search(cfg: dict, query: str) -> str:
    """Yahoo, slowly: of the engines ddgs reaches without a key, only this one answered in our tests (2026-12-27), and it refuses fast callers."""
    global _last_search
    for wait in cfg["search_waits"]:
        time.sleep(max(0, _last_search + wait - time.time()))
        _last_search = time.time()
        try:
            rows = DDGS(timeout=20).text(query, region="fr-fr", max_results=cfg["search_results"], backend="yahoo")
        except DDGSException:
            continue
        if rows:
            return "\n\n".join(f"{r['title']}\n{r['href']}\n{r['body']}" for r in rows)
    return "SEARCH FAILED: the search engine returned nothing. This may be a fault of the tool: try other words."


def _refuse(cfg: dict, url: str) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        return "only http and https addresses"
    if any(host == b or host.endswith("." + b) for b in cfg["blocked_hosts"]):
        return "this site is blocked"
    if any(not ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(host, None)):
        return "not a public address"
    return None


def open_page(cfg: dict, url: str, start: int = 0) -> str:
    for _ in range(6):
        if reason := _refuse(cfg, url):
            return f"Not opened: {reason}."
        with requests.get(url, headers=AGENT, timeout=30, stream=True, allow_redirects=False) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["Location"])
                continue
            if r.status_code != 200:
                return f"Not opened: HTTP {r.status_code}."
            body = b""
            for chunk in r.iter_content(65536):
                body += chunk
                if len(body) > MAX_BYTES:
                    return "Not opened: file too large."
            kind = r.headers.get("Content-Type", "")
        break
    else:
        return "Not opened: too many redirects."
    if body[:5] == b"%PDF-":
        text = "\n".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(body))
    elif "html" in kind or "text" in kind or "json" in kind:
        soup = BeautifulSoup(body, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "noscript", "svg"]):
            tag.decompose()
        text = soup.get_text("\n")
    else:
        return f"Not opened: {kind or 'unknown'} is not text."
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    start, size = max(0, int(start)), cfg["page_chars"]
    more = f"\n[characters {start} to {start + size} of {len(text)}; continue with start={start + size}]" if len(text) > start + size else ""
    return (text[start:start + size] or "No text on this page.") + more
