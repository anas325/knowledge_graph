"""Local pipeline monitor: one page that shows what each pipeline wrote and how fresh it is.

Read-only, except the decisions taken on /review. Serves http://127.0.0.1:8765 (MONITOR_PORT to change), bound to localhost only.
The page polls /api/status every 10 s; the tender gate (heavier) is recomputed in the background, at most
once a minute and one at a time, so a slow gate never delays the page. Selecting a row of the latest
extractions reads /api/extraction (result + page text) and /api/document (the stored file itself).
/review lists the tenders near a major project that nobody has decided, each beside its stored file; its buttons
write seed/project_link_decisions.csv (monitor/review.py).

Usage: uv run python -m monitor.server
"""

import io
import json
import os
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from db import pg
from monitor import review
from tenders.parser import parse_list_page

PORT = int(os.getenv("MONITOR_PORT", "8765"))
PAGE = Path(__file__).with_name("index.html")
REVIEW_PAGE = Path(__file__).with_name("review.html")
STALE_HOURS = 48   # PRD: alert when a source returns nothing for 24-48 hours

# (label, table, timestamp column, pipeline)
TABLES = [
    ("RSS articles", "raw_articles", "fetched_at", "rss"),
    ("GDELT files", "gdelt_files", "processed_at", "gdelt"),
    ("GDELT rows", "gdelt_gkg_raw", "fetched_at", "gdelt"),
    ("Tender notices", "tender_notices_raw", "fetched_at", "tenders"),
    ("Notice files", "tender_documents_raw", "fetched_at", "tenders"),
    ("Bid openings", "tender_openings_raw", "fetched_at", "tenders"),
    ("Open notices", "tender_open_raw", "fetched_at", "tenders"),
    ("Plans listed", "tender_plans_raw", "fetched_at", "tenders"),
    ("Plan files", "tender_plan_files_raw", "fetched_at", "tenders"),
    ("Planned contracts", "tender_plan_items", "created_at", "tenders"),
    ("OCR pages", "tender_document_text", "created_at", "tenders"),
    ("Extractions", "tender_extractions", "created_at", "tenders"),
    ("Daily run steps", "pipeline_runs", "finished_at", "tenders"),
    ("Census rows", "census_population", "loaded_at", "seed"),
]

_gate_cache: dict = {"at": float("-inf"), "data": None}
_gate_lock = threading.Lock()   # held while a gate computation runs


def _iso(ts):
    return ts.isoformat() if ts else None


def tables(conn) -> list[dict]:
    out = []
    for label, table, col, pipeline in TABLES:
        try:
            total, last, h1, h24 = conn.execute(
                f"SELECT count(*), max({col}), count(*) FILTER (WHERE {col} > now() - interval '1 hour'), "
                f"count(*) FILTER (WHERE {col} > now() - interval '24 hours') FROM {table}").fetchone()
        except Exception as e:   # table missing before a pipeline's first run
            out.append({"label": label, "table": table, "pipeline": pipeline, "error": str(e).splitlines()[0]})
            continue
        out.append({"label": label, "table": table, "pipeline": pipeline, "total": total,
                    "last": _iso(last), "last_hour": h1, "last_24h": h24})
    return out


def tenders(conn) -> dict:
    from tenders.extract import PROMPT_VERSION, _llm_cfg, settled_lots
    model = _llm_cfg(None)["model"]
    q = lambda sql, *a: conn.execute(sql, a).fetchone()[0]
    with_files = q("SELECT count(DISTINCT (org_acronyme, ref_consultation)) FROM tender_documents_raw")
    with_text = q("""SELECT count(DISTINCT (d.org_acronyme, d.ref_consultation)) FROM tender_documents_raw d
                     JOIN tender_document_text t ON t.org_acronyme = d.org_acronyme AND t.id_avis = d.id_avis""")
    extracted = q("SELECT count(*) FROM tender_extractions WHERE model = %s AND prompt_version = %s",
                  model, PROMPT_VERSION)
    recent = conn.execute(
        """SELECT count(*) FILTER (WHERE created_at > now() - interval '10 minutes'), max(created_at)
           FROM tender_extractions WHERE model = %s AND prompt_version = %s""", (model, PROMPT_VERSION)).fetchone()
    latest = conn.execute(
        """SELECT n.list_html, e.created_at, e.result, n.org_acronyme, n.ref_consultation
           FROM tender_extractions e JOIN tender_notices_raw n USING (org_acronyme, ref_consultation)
           WHERE e.model = %s AND e.prompt_version = %s
           ORDER BY e.created_at DESC LIMIT 8""", (model, PROMPT_VERSION)).fetchall()
    runs = conn.execute(
        """SELECT model, prompt_version, count(*), max(created_at) FROM tender_extractions
           GROUP BY 1, 2 ORDER BY max(created_at) DESC""").fetchall()
    per_min = recent[0] / 10
    pending = max(with_text - extracted, 0)
    return {
        "model": model, "prompt_version": PROMPT_VERSION,
        "funnel": {"notices": q("SELECT count(*) FROM tender_notices_raw"), "with_files": with_files,
                   "with_text": with_text, "extracted": extracted},
        "rate_per_min": per_min, "pending": pending,
        "eta_min": round(pending / per_min) if per_min and pending else None,
        "last_extraction": _iso(recent[1]),
        "latest": [{
            "org": org, "id": ref, "ref": card.reference, "buyer": card.buyer, "at": _iso(at), "locality": r.get("locality"),
            "lots": [{"outcome": l["outcome"], "winner": l["winner"], "amount": l["amount_mad"],
                      "winner_ok": l["winner_grounded"], "amount_ok": l["amount_grounded"]} for l in settled_lots(r)],
        } for list_html, at, r, org, ref in latest for card in [parse_list_page(f"<div>{list_html}</div>")[0]]],
        "runs": [{"model": m, "prompt_version": p, "count": c, "last": _iso(t)} for m, p, c, t in runs],
    }


def collection(conn) -> dict:
    """Award results through the three steps: downloaded, read (OCR), extracted. Rates cover the last 10 minutes,
    or the time since the run began if that is shorter."""
    from tenders.extract import PROMPT_VERSION, _llm_cfg
    model = _llm_cfg(None)["model"]
    run = conn.execute(
        """SELECT started_at, on_display, to_fetch, failed, finished_at,
                  (SELECT count(*) FROM tender_notices_raw n WHERE n.fetched_at >= r.started_at)
           FROM tender_collect_runs r ORDER BY id DESC LIMIT 1""").fetchone()
    stored, stored_10, stored_last = conn.execute(
        """SELECT count(*), count(*) FILTER (WHERE fetched_at > now() - interval '10 minutes'), max(fetched_at)
           FROM tender_notices_raw""").fetchone()
    read, read_10, read_last = conn.execute(
        """SELECT count(*), count(*) FILTER (WHERE at > now() - interval '10 minutes'), max(at) FROM (
               SELECT min(t.created_at) AS at FROM tender_documents_raw d
               JOIN tender_document_text t ON t.org_acronyme = d.org_acronyme AND t.id_avis = d.id_avis
               GROUP BY d.org_acronyme, d.ref_consultation) x""").fetchone()
    done, done_10, done_last, today = conn.execute(
        """SELECT count(*), count(*) FILTER (WHERE created_at > now() - interval '10 minutes'), max(created_at),
                  count(*) FILTER (WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')
           FROM tender_extractions WHERE model = %s AND prompt_version = %s""", (model, PROMPT_VERSION)).fetchone()
    to_get = max(run[2] - run[5] - run[3], 0) if run and not run[4] else 0
    goal = stored + to_get

    age = (datetime.now(timezone.utc) - run[0]).total_seconds() / 60 if run else 10
    window = min(10, max(age, 1))

    def step(label, n, last_10, last):
        left = max(goal - n, 0)
        per_min = last_10 / window
        return {"label": label, "done": n, "left": left, "per_min": per_min, "last": _iso(last),
                "eta_min": round(left / per_min) if per_min and left else None}

    return {"goal": goal, "extracted_today": today,
            "run": {"started": _iso(run[0]), "on_display": run[1], "to_fetch": run[2], "failed": run[3],
                    "finished": _iso(run[4]), "fetched": run[5]} if run else None,
            "steps": [step("Downloaded", stored, stored_10, stored_last), step("Read (OCR)", read, read_10, read_last),
                      step("Extracted (AI)", done, done_10, done_last)]}


def plans(conn) -> dict:
    """Buyers' plan files through the two steps: read (tables per page), then turned into planned contracts.
    Counts are for the current version of each step; `before` is the version it replaces."""
    from tenders.plan_items import VERSION as ITEMS
    from tenders.plan_tables import VERSION as TABLES
    files = conn.execute("SELECT count(*) FROM tender_plan_files_raw").fetchone()[0]

    def step(label, table, version):
        done, rows, last, per_min = conn.execute(
            f"""WITH p AS (SELECT count(*) AS n, max(created_at) AS at FROM {table} WHERE version = %s
                           GROUP BY org_acronyme, plan_id)
                SELECT count(*), coalesce(sum(n), 0)::int, max(at),
                       count(*) FILTER (WHERE at > now() - interval '10 minutes')
                       / least(10, greatest(1, extract(epoch FROM now() - min(at)) / 60))::float FROM p""",
            (version,)).fetchone()
        before = conn.execute(
            f"""SELECT version, count(*), count(DISTINCT (org_acronyme, plan_id)) FROM {table} WHERE version <> %s
                GROUP BY 1 ORDER BY max(created_at) DESC LIMIT 1""", (version,)).fetchone()
        # Files that no version could read (old Word format) are not waited for.
        goal = max(done, before[2]) if before else files
        left = goal - done
        return {"label": label, "version": version, "done": done, "goal": goal, "left": left, "rows": rows,
                "last": _iso(last), "per_min": per_min, "eta_min": round(left / per_min) if per_min and left else None,
                "before": {"version": before[0], "rows": before[1]} if before else None}

    return {"files": files, "steps": [step("Files read", "tender_plan_tables", TABLES),
                                      step("Lines extracted", "tender_plan_items", ITEMS)]}


def _zip_members(content: bytes) -> list[str]:
    """Files inside a zip, named as in tender_document_text.member; [] for any other file (.docx and .xlsx included)."""
    if not zipfile.is_zipfile(io.BytesIO(content)):
        return []
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = z.namelist()
    return [] if "[Content_Types].xml" in names else [n for n in names if not n.endswith("/")]


def _inline_type(content: bytes) -> str | None:
    """Content type of a file the browser can show, judged by its first bytes; None = download only."""
    for magic, ctype in ((b"%PDF", "application/pdf"), (b"\xff\xd8\xff", "image/jpeg"),
                         (b"\x89PNG", "image/png"), (b"GIF8", "image/gif")):
        if content.startswith(magic):
            return ctype
    return None


def _read_member(content: bytes, member: str) -> bytes | None:
    if not member:
        return content
    if member not in _zip_members(content):
        return None
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        return z.read(member)


def _files(content: bytes, name: str) -> list[dict]:
    """What a stored file holds: itself, or each file of a zip, and whether the browser can show it."""
    out = []
    for member in _zip_members(content) or [""]:
        ctype = _inline_type(_read_member(content, member))
        out.append({"member": member, "name": member or name,
                    "kind": "pdf" if ctype == "application/pdf" else "image" if ctype else "other"})
    return out


def extraction(conn, org: str, ref: str) -> dict | None:
    """One notice: its extraction (current model and prompt version), its files and the text read from them."""
    from tenders.extract import PROMPT_VERSION, _llm_cfg, settled_lots
    cfg = _llm_cfg(None)
    row = conn.execute(
        """SELECT n.list_html, e.result, e.created_at
           FROM tender_extractions e JOIN tender_notices_raw n USING (org_acronyme, ref_consultation)
           WHERE e.org_acronyme = %s AND e.ref_consultation = %s AND e.model = %s AND e.prompt_version = %s""",
        (org, ref, cfg["model"], PROMPT_VERSION)).fetchone()
    if not row:
        return None
    list_html, result, at = row
    card = parse_list_page(f"<div>{list_html}</div>")[0]
    files = []
    for avis, name, content in conn.execute(
            """SELECT id_avis, file_name, content FROM tender_documents_raw
               WHERE org_acronyme = %s AND ref_consultation = %s ORDER BY id_avis""", (org, ref)):
        files += [{"avis": avis, **f} for f in _files(bytes(content), name or avis)]
    pages = conn.execute(
        """SELECT d.id_avis, t.member, t.page, t.engine, t.text
           FROM tender_documents_raw d JOIN tender_document_text_best t USING (org_acronyme, id_avis)
           WHERE d.org_acronyme = %s AND d.ref_consultation = %s
           ORDER BY d.id_avis, t.member, t.page""", (org, ref)).fetchall()
    return {"org": org, "id": ref, "ref": card.reference, "buyer": card.buyer, "object": card.objet,
            "places": card.places, "at": _iso(at), "model": cfg["model"], "prompt_version": PROMPT_VERSION,
            "result": result, "lots": settled_lots(result), "files": files,
            "max_text_chars": cfg.get("max_text_chars", 12000),   # extract.py cuts the joined pages here
            "pages": [{"avis": a, "member": m, "page": p, "engine": e, "text": t} for a, m, p, e, t in pages]}


def document(conn, org: str, avis: str, member: str) -> tuple[str, bytes] | None:
    """(file name, bytes) of a stored notice file, or of one file inside a stored zip."""
    row = conn.execute("SELECT file_name, content FROM tender_documents_raw WHERE org_acronyme = %s AND id_avis = %s",
                       (org, avis)).fetchone()
    content = _read_member(bytes(row[1]), member) if row else None
    return None if content is None else (member.rsplit("/", 1)[-1] or row[0] or avis, content)


def plan_file(conn, org: str, plan: str, member: str) -> tuple[str, bytes] | None:
    """(file name, bytes) of a buyer's stored plan."""
    row = conn.execute("SELECT file_name, content FROM tender_plan_files_raw WHERE org_acronyme = %s AND plan_id = %s",
                       (org, plan)).fetchone()
    content = _read_member(bytes(row[1]), member) if row else None
    return None if content is None else (member.rsplit("/", 1)[-1] or row[0] or plan, content)


def _refresh_gate() -> None:
    try:
        from tenders.extract import gate_stats
        data = gate_stats(delays=False)
        data.pop("delays", None)
    except Exception as e:
        data = {"error": (str(e) or repr(e)).splitlines()[0]}
    _gate_cache.update(at=time.monotonic(), data=data)
    _gate_lock.release()


def daily(conn) -> list[dict]:
    """Steps of the latest daily run (tenders/daily.py) recorded so far."""
    rows = conn.execute("""SELECT run_at, step, status, problem, attempts, finished_at, extract(epoch FROM finished_at - started_at)::int
                           FROM pipeline_runs WHERE run_at = (SELECT max(run_at) FROM pipeline_runs) ORDER BY started_at""").fetchall()
    return [{"run_at": _iso(r), "step": s, "status": st, "problem": p, "attempts": a, "finished": _iso(f), "seconds": sec}
            for r, s, st, p, a, f, sec in rows]


def daily_running(conn) -> bool:
    """Whether a daily run is going now: it holds an advisory lock for as long as it runs."""
    from tenders.daily import LOCK
    return conn.execute("SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND classid = 0 AND objid = %s)",
                        (LOCK,)).fetchone()[0]


def gate() -> dict | None:
    """Last computed gate (None until the first one is ready); starts a refresh when it is over a minute old."""
    if time.monotonic() - _gate_cache["at"] > 60 and _gate_lock.acquire(blocking=False):
        threading.Thread(target=_refresh_gate, daemon=True).start()
    return _gate_cache["data"]


def graph() -> dict:
    try:
        from db.db import get_graph
        res = get_graph().query("MATCH (n) RETURN labels(n)[0] AS label, count(n) ORDER BY count(n) DESC")
        return {"labels": [{"label": l, "count": c} for l, c in res.result_set]}
    except Exception as e:
        return {"error": str(e).splitlines()[0]}


def status() -> dict:
    with pg.connect() as conn:
        out = {"now": datetime.now(timezone.utc).isoformat(), "stale_hours": STALE_HOURS,
               "tables": tables(conn), "tenders": tenders(conn),
               "collection": collection(conn), "plans": plans(conn), "daily": daily(conn),
               "daily_running": daily_running(conn)}
    out["gate"] = gate()
    out["graph"] = graph()
    return out


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        arg = lambda name: parse_qs(url.query).get(name, [""])[0]
        if url.path == "/":
            self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
        elif url.path == "/api/status":
            self._json(status)
        elif url.path == "/api/extraction":
            def detail():
                with pg.connect() as conn:
                    return extraction(conn, arg("org"), arg("id"))
            self._json(detail)
        elif url.path == "/review":
            self._send(200, "text/html; charset=utf-8", REVIEW_PAGE.read_bytes())
        elif url.path == "/api/review":
            def waiting():
                with pg.connect() as conn:
                    return review.waiting(conn)
            self._json(waiting)
        elif url.path == "/api/review/item":
            def one():
                with pg.connect() as conn:
                    return review.item(conn, arg("kind"), arg("key"), arg("projects").split(), _files)
            self._json(one)
        elif url.path in ("/api/document", "/api/plan-file"):
            try:
                with pg.connect() as conn:
                    found = (document(conn, arg("org"), arg("avis"), arg("member")) if url.path == "/api/document"
                             else plan_file(conn, arg("org"), arg("plan"), arg("member")))
            except Exception as e:
                return self._send(500, "text/plain; charset=utf-8", str(e).encode())
            if not found:
                return self._send(404, "text/plain", b"not found")
            name, content = found
            ctype = _inline_type(content)
            self._send(200, ctype or "application/octet-stream", content, {
                "Content-Disposition": f"{'inline' if ctype else 'attachment'}; filename*=UTF-8''{quote(name, safe='')}"})
        else:
            self._send(404, "text/plain", b"not found")

    def do_POST(self):
        """The only write: one decision of the review page. Only that page may ask for it, not another site open in the
        browser: its own Origin and Host are required, and JSON, which other sites cannot send without permission."""
        ours = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin", "")
        if self.path != "/api/review/decide":
            return self._send(404, "text/plain", b"not found")
        if host not in ours or origin != f"http://{host}" or self.headers.get_content_type() != "application/json":
            return self._send(403, "application/json", b'{"error": "not allowed from here"}')
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 10_000:
                raise ValueError("bad request size")
            asked = json.loads(self.rfile.read(size))
            fields = [asked[k] for k in ("kind", "key", "project", "decision", "note")]
            if not all(isinstance(f, str) for f in fields):
                raise ValueError("every field must be text")
        except (ValueError, KeyError, TypeError) as e:
            return self._send(400, "application/json", json.dumps({"error": f"bad request: {e}"}).encode())

        def save():
            with pg.connect() as conn:
                review.decide(conn, *fields)
            return {"saved": asked["decision"]}
        self._json(save)

    def _json(self, make):
        try:
            data = make()
            code = 200 if data is not None else 404
            body = json.dumps(data if data is not None else {"error": "not found"}, default=str).encode()
        except Exception as e:
            code, body = 500, json.dumps({"error": str(e)}).encode()
        self._send(code, "application/json", body)

    def _send(self, code, ctype, body, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")   # stored files come from the web
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):   # keep stdout quiet; errors still raise
        pass


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Pipeline monitor on http://127.0.0.1:{PORT} (Ctrl+C to stop)")
    server.serve_forever()


if __name__ == "__main__":
    main()
