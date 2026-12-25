"""Local pipeline monitor: one page that shows what each pipeline wrote and how fresh it is.

Read-only. Serves http://127.0.0.1:8765 (MONITOR_PORT to change), bound to localhost only.
The page polls /api/status every 10 s; the tender gate (heavier) is recomputed in the background, at most
once a minute and one at a time, so a slow gate never delays the page.

Usage: uv run python -m monitor.server
"""

import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from db import pg
from tenders.parser import parse_list_page

PORT = int(os.getenv("MONITOR_PORT", "8765"))
PAGE = Path(__file__).with_name("index.html")
STALE_HOURS = 48   # PRD: alert when a source returns nothing for 24-48 hours

# (label, table, timestamp column, pipeline)
TABLES = [
    ("RSS articles", "raw_articles", "fetched_at", "rss"),
    ("GDELT files", "gdelt_files", "processed_at", "gdelt"),
    ("GDELT rows", "gdelt_gkg_raw", "fetched_at", "gdelt"),
    ("Tender notices", "tender_notices_raw", "fetched_at", "tenders"),
    ("Notice files", "tender_documents_raw", "fetched_at", "tenders"),
    ("Open notices", "tender_open_raw", "fetched_at", "tenders"),
    ("Plans listed", "tender_plans_raw", "fetched_at", "tenders"),
    ("Plan files", "tender_plan_files_raw", "fetched_at", "tenders"),
    ("Planned contracts", "tender_plan_items", "created_at", "tenders"),
    ("OCR pages", "tender_document_text", "created_at", "tenders"),
    ("Extractions", "tender_extractions", "created_at", "tenders"),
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
        """SELECT n.list_html, e.created_at, e.result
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
            "ref": card.reference, "buyer": card.buyer, "at": _iso(at), "locality": r.get("locality"),
            "lots": [{"outcome": l["outcome"], "winner": l["winner"], "amount": l["amount_mad"],
                      "winner_ok": l["winner_grounded"], "amount_ok": l["amount_grounded"]} for l in settled_lots(r)],
        } for list_html, at, r in latest for card in [parse_list_page(f"<div>{list_html}</div>")[0]]],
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


def _refresh_gate() -> None:
    try:
        from tenders.extract import gate_stats
        data = gate_stats(delays=False)
        data.pop("delays", None)
    except Exception as e:
        data = {"error": (str(e) or repr(e)).splitlines()[0]}
    _gate_cache.update(at=time.monotonic(), data=data)
    _gate_lock.release()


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
               "collection": collection(conn)}
    out["gate"] = gate()
    out["graph"] = graph()
    return out


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
        elif self.path == "/api/status":
            try:
                body, code = json.dumps(status(), default=str).encode(), 200
            except Exception as e:
                body, code = json.dumps({"error": str(e)}).encode(), 500
            self._send(code, "application/json", body)
        else:
            self._send(404, "text/plain", b"not found")

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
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
