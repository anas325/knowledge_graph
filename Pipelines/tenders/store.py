"""Raw storage for the tender portal (PostgreSQL, append-only)."""

import hashlib

import psycopg


def known_notices(conn: psycopg.Connection) -> set[tuple[str, str]]:
    rows = conn.execute("SELECT org_acronyme, ref_consultation FROM tender_notices_raw").fetchall()
    return {(r[0], r[1]) for r in rows}


def known_documents(conn: psycopg.Connection) -> set[tuple[str, str]]:
    rows = conn.execute("SELECT org_acronyme, id_avis FROM tender_documents_raw").fetchall()
    return {(r[0], r[1]) for r in rows}


def store_document(conn: psycopg.Connection, org: str, ref: str, id_avis: str,
                   file_name: str | None, content: bytes) -> None:
    conn.execute(
        """
        INSERT INTO tender_documents_raw
            (org_acronyme, ref_consultation, id_avis, file_name, content, sha256)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (org_acronyme, id_avis) DO NOTHING
        """,
        (org, ref, id_avis, file_name, content, hashlib.sha256(content).hexdigest()),
    )


def store_notice(conn: psycopg.Connection, org: str, ref: str, announce_type: int,
                 list_html: str, detail_html: str) -> None:
    conn.execute(
        """
        INSERT INTO tender_notices_raw
            (org_acronyme, ref_consultation, announce_type, list_html, detail_html)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (org_acronyme, ref_consultation) DO NOTHING
        """,
        (org, ref, announce_type, list_html, detail_html),
    )
