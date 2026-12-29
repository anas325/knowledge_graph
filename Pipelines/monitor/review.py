"""The review list of silver/project_match.py for the monitor: tenders near a major project that nobody has decided, with
what is known about each and its stored files. The buttons of the page write seed/project_link_decisions.csv, nothing
else; the links change at the next silver.build."""

import csv
import io
import os
import threading
from collections import defaultdict

from silver.graph import PORTAL
from silver.project_match import DECISIONS, SEED, ToDecide, judgements, stored_rows

SUGGESTIONS = SEED / "project_link_suggestions.csv"
_ITEMS = {"award": "silver.tenders WHERE tender_id", "open": "silver.open_notices WHERE notice_id",
          "planned": "silver.planned_contracts WHERE planned_id"}
_lock = threading.Lock()    # one writer of the decisions file at a time
_BUYER = "(SELECT name FROM silver.buyers b WHERE b.buyer_id = x.buyer_id)"
QUERIES = {
    "award": f"SELECT x.*, {_BUYER} AS buyer FROM silver.tenders x WHERE tender_id = %s",
    "open": f"SELECT x.*, {_BUYER} AS buyer FROM silver.open_notices x WHERE notice_id = %s",
    "planned": f"""SELECT x.*, {_BUYER} AS buyer, p.year AS plan_year, p.file_name FROM silver.planned_contracts x
                   JOIN silver.plans p USING (plan_key) WHERE planned_id = %s""",
}


def _dicts(cur) -> list[dict]:
    names = [c.name for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def waiting(conn) -> list[dict]:
    review: dict[str, list] = defaultdict(list)
    stored_rows(conn, review)
    found = [x for part in review.values() for x in part if isinstance(x, ToDecide)]
    with SUGGESTIONS.open(encoding="utf-8") as f:
        says = {(r["kind"], r["item_key"], r["project_id"]): r for r in csv.DictReader(f)}
    names = dict(conn.execute("SELECT project_id, name FROM silver.projects").fetchall())
    titles, asked = {}, {}      # asked: the LLM reads a planned contract with its plan's project column
    for kind, key, title, buyer, column in conn.execute(
            """SELECT 'award', tender_id, title, buyer_id, NULL FROM silver.tenders
               UNION ALL SELECT 'open', notice_id, title, buyer_id, NULL FROM silver.open_notices
               UNION ALL SELECT 'planned', planned_id, object, buyer_id, project FROM silver.planned_contracts"""):
        titles[kind, key], asked[kind, key] = title, (buyer, " // ".join(filter(None, (column, title))))
    judged = judgements(conn)
    out = []
    for x in found:
        near = []
        for pid, why in x.near.items():
            s = says.get((x.kind, x.item_key, pid), {})
            llm = judged.get(asked[x.kind, x.item_key], {}).get(pid, (None,))
            near.append({"llm": llm[0], "id": pid, "name": names.get(pid, pid), "why": why, "suggestion": s.get("suggestion"), "note": s.get("note")})
        out.append({"kind": x.kind, "key": x.item_key, "title": titles[x.kind, x.item_key], "near": near})
    return out


def decide(conn, kind: str, key: str, project: str, decision: str, note: str) -> None:
    """Write one decision, replacing an earlier one on the same tender and project; "undo" only removes it.
    A wrong line would stop silver.build, so everything is checked first."""
    if decision not in ("same", "different", "undo"):
        raise ValueError(f"unknown decision {decision!r}")
    if kind not in _ITEMS or not conn.execute(f"SELECT 1 FROM {_ITEMS[kind]} = %s", (key,)).fetchone():
        raise ValueError(f"no {kind} {key} in silver")
    if not conn.execute("SELECT 1 FROM silver.projects WHERE project_id = %s", (project,)).fetchone():
        raise ValueError(f"unknown project {project!r}")
    with _lock:
        with DECISIONS.open(encoding="utf-8", newline="") as f:
            text = f.read()
        reader = csv.DictReader(io.StringIO(text))
        rows = [r for r in reader if (r["kind"], r["item_key"], r["project_id"]) != (kind, key, project)]
        if decision != "undo":
            rows.append({"kind": kind, "item_key": key, "project_id": project, "decision": decision,
                         "note": " ".join(note.split())[:300] or "decided on the review page"})
        out = io.StringIO()
        writer = csv.DictWriter(out, reader.fieldnames, lineterminator="\r\n" if "\r\n" in text else "\n")
        writer.writeheader()
        writer.writerows(rows)
        new = DECISIONS.with_suffix(".tmp")         # replaced in one step: a crash never leaves half a file
        new.write_text(out.getvalue(), encoding="utf-8", newline="")
        os.replace(new, DECISIONS)


def _linked(conn, pid: str) -> dict:
    """The project, and tenders already linked to it, to compare with."""
    found = _dicts(conn.execute("SELECT * FROM silver.projects WHERE project_id = %s", (pid,)))
    if not found:
        return {"project_id": pid, "linked": [], "total": 0}
    rows = conn.execute(
        """SELECT l.kind, coalesce(t.title, o.title, p.object), count(*) OVER () FROM silver.project_links l
           LEFT JOIN silver.tenders t ON l.kind = 'award' AND t.tender_id = l.item_key
           LEFT JOIN silver.open_notices o ON l.kind = 'open' AND o.notice_id = l.item_key
           LEFT JOIN silver.planned_contracts p ON l.kind = 'planned' AND p.planned_id = l.item_key
           WHERE l.project_id = %s ORDER BY l.kind, l.item_key LIMIT 6""", (pid,)).fetchall()
    return found[0] | {"linked": [{"kind": k, "title": t} for k, t, _ in rows], "total": rows[0][2] if rows else 0}


def item(conn, kind: str, key: str, projects: list[str], members) -> dict | None:
    """One tender. `members(content)` lists what a stored file holds, as [{member, name, kind}]."""
    found = _dicts(conn.execute(QUERIES[kind], (key,))) if kind in QUERIES else []
    if not found:
        return None
    out = {"kind": kind, "key": key, "facts": found[0], "lots": [], "files": [], "pages": [], "portal": None,
           "projects": [_linked(conn, p) for p in projects]}
    if kind == "award":
        out["lots"] = _dicts(conn.execute(
            """SELECT lot_label, outcome, amount_mad, amount_status, (SELECT string_agg(w.name, ' + ' ORDER BY member_no)
                      FROM silver.lot_winners w WHERE w.tender_id = l.tender_id AND w.lot_no = l.lot_no) AS winner
               FROM silver.lots l WHERE tender_id = %s ORDER BY lot_no""", (key,)))
        notices = "SELECT org_acronyme, ref_consultation FROM silver.tender_notices WHERE tender_id = %s"
        for org, avis, name, content in conn.execute(
                f"""SELECT org_acronyme, id_avis, file_name, content FROM tender_documents_raw
                    WHERE (org_acronyme, ref_consultation) IN ({notices}) ORDER BY fetched_at DESC, id_avis""", (key,)).fetchall():
            out["files"] += [{"url": "/api/document", "args": {"org": org, "avis": avis, "member": m["member"]}, "page": None, **m}
                             for m in members(bytes(content), name or avis)]
        out["pages"] = [{"page": p, "text": t} for p, t in conn.execute(
            f"""SELECT t.page, t.text FROM tender_documents_raw d JOIN tender_document_text_best t USING (org_acronyme, id_avis)
                WHERE (d.org_acronyme, d.ref_consultation) IN ({notices}) ORDER BY d.fetched_at DESC, d.id_avis, t.member, t.page""", (key,))]
    if kind == "planned":
        org, plan, line = key.split(":")
        at = conn.execute("""SELECT member, page FROM tender_plan_items WHERE org_acronyme = %s AND plan_id = %s AND item = %s
                             ORDER BY created_at DESC LIMIT 1""", (org, plan, int(line))).fetchone() or ("", None)
        out["facts"]["page"] = at[1]
        row = conn.execute("SELECT file_name, content FROM tender_plan_files_raw WHERE org_acronyme = %s AND plan_id = %s", (org, plan)).fetchone()
        if row:
            out["files"] = [{"url": "/api/plan-file", "args": {"org": org, "plan": plan, "member": m["member"]}, "page": at[1], **m}
                            for m in members(bytes(row[1]), row[0] or plan) if m["member"] == at[0]]
    else:
        org, ref = key.split(":")
        out["portal"] = PORTAL.format(ref, org)
    return out
