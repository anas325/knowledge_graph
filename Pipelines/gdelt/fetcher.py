"""Discover and download GDELT 2.0 GKG files (one every 15 minutes)."""

from datetime import datetime, timedelta, timezone

import requests


def candidate_stamps(lookback_hours: int, now: datetime | None = None) -> list[str]:
    """15-minute file timestamps (YYYYMMDDHHMMSS), oldest first, within the lookback window."""
    now = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    latest = now.replace(minute=now.minute - now.minute % 15)
    count = lookback_hours * 4
    return [
        (latest - timedelta(minutes=15 * i)).strftime("%Y%m%d%H%M%S")
        for i in reversed(range(count + 1))
    ]


def file_name(stamp: str) -> str:
    return f"{stamp}.gkg.csv.zip"


def download(base_url: str, stamp: str, timeout: int) -> bytes | None:
    """Return the zip bytes, or None if the file is not published (404)."""
    resp = requests.get(f"{base_url}/{file_name(stamp)}", timeout=timeout)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.content
