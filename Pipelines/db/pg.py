"""PostgreSQL raw store: untouched source data, linked to the graph by URL / record ID."""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def connect() -> psycopg.Connection:
    """Connect using DATABASE_URL, e.g. postgresql://user:password@localhost:5432/knowledge_graph."""
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("Missing environment variable: DATABASE_URL")
    return psycopg.connect(dsn, autocommit=True)


def ensure_schema(conn: psycopg.Connection) -> None:
    """Apply schema.sql. The lock makes jobs that start together take turns (they deadlocked otherwise)."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('knowledge_graph_schema'))")
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
