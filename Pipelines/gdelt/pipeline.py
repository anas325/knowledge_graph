"""
GDELT 2.0 GKG live pipeline: download new 15-minute files, keep Morocco-related
records, store raw rows in PostgreSQL and facts in FalkorDB.
Resumable: processed files are recorded in the gdelt_files table.

Usage:
    cd Pipelines
    uv run python -m gdelt.pipeline
    uv run python -m gdelt.pipeline --lookback-hours 48   # catch up after downtime
"""

import argparse
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()

CONFIG_FILE = Path(__file__).parent.parent / "config" / "gdelt.yaml"

from db import pg
from db.db import get_graph
from gdelt.fetcher import candidate_stamps, download, file_name
from gdelt.loader import (
    ensure_constraints,
    get_processed_files,
    mark_file_processed,
    store_raw_records,
    store_records,
)
from gdelt.parser import is_relevant, iter_records


def main(lookback_hours: int | None = None) -> None:
    with open(CONFIG_FILE, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    flt = config.get("filter", {})
    country_codes = set(flt.get("country_codes", []))
    suffixes = tuple(s.lower() for s in flt.get("source_domain_suffixes", []))
    base_url = config["base_url"]
    timeout = config.get("request_timeout", 60)
    hours = lookback_hours or config.get("lookback_hours", 6)

    graph = get_graph()
    graph.query("RETURN 1")  # fail fast if unreachable
    ensure_constraints(graph)

    with pg.connect() as conn:
        pg.ensure_schema(conn)
        processed = get_processed_files(conn)
        pending = [s for s in candidate_stamps(hours) if file_name(s) not in processed]
        print(f"=== GDELT GKG pipeline === {len(pending)} files to check (lookback {hours}h)")

        total_kept = 0
        for stamp in tqdm(pending):
            name = file_name(stamp)
            try:
                data = download(base_url, stamp, timeout)
            except Exception as e:
                print(f"  [WARN] {name} download failed: {e}")
                continue
            if data is None:
                continue  # not published yet; retried next run

            total = 0
            kept = []
            for record in iter_records(data):
                total += 1
                if is_relevant(record, country_codes, suffixes):
                    kept.append(record)

            # Raw first, then graph, then the file marker: a crash leaves the file to redo.
            store_raw_records(conn, name, kept)
            store_records(graph, kept)
            mark_file_processed(conn, name, len(kept), total)
            total_kept += len(kept)

        print(f"Done. Stored {total_kept} Morocco-related records.")


if __name__ == "__main__":
    missing = [v for v in ("FALKORDB_PASSWORD", "DATABASE_URL") if not os.getenv(v)]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}")
    ap = argparse.ArgumentParser()
    ap.add_argument("--lookback-hours", type=int, default=None)
    main(ap.parse_args().lookback_hours)
