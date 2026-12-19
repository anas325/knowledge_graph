"""Parse GDELT 2.0 GKG rows (tab-separated, 27 columns) into GkgRecord objects."""

import csv
import io
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterator

csv.field_size_limit(10**8)

# Column indexes (GKG 2.1 codebook)
_ID, _DATE, _SOURCE, _URL = 0, 1, 3, 4
_THEMES, _LOCATIONS, _PERSONS, _ORGS, _TONE = 8, 10, 12, 14, 15
_MIN_COLUMNS = 16


@dataclass
class Location:
    id: str
    name: str
    country_code: str
    adm1: str
    lat: float | None
    lon: float | None


@dataclass
class GkgRecord:
    record_id: str
    url: str
    source: str
    published_at: datetime
    tone: float | None
    positive: float | None
    negative: float | None
    polarity: float | None
    word_count: int | None
    themes: list[str] = field(default_factory=list)
    locations: list[Location] = field(default_factory=list)
    persons: list[str] = field(default_factory=list)
    organizations: list[str] = field(default_factory=list)


def normalize_name(name: str) -> str:
    """ASCII-folded, lowercased key; same rule as rss.models PersonMention.normalized_name."""
    nfkd = unicodedata.normalize("NFKD", name)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def _float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _names(field_value: str) -> list[str]:
    """'Name,offset;Name,offset' -> unique names, order preserved."""
    seen: dict[str, None] = {}
    for block in field_value.split(";"):
        name = block.split(",")[0].strip()
        if name:
            seen.setdefault(name, None)
    return list(seen)


def _themes(field_value: str) -> list[str]:
    return _names(field_value)


def _locations(field_value: str) -> list[Location]:
    """Blocks 'Type#FullName#CountryCode#ADM1#ADM2#Lat#Long#FeatureID#Offset' separated by ';'."""
    out: dict[str, Location] = {}
    for block in field_value.split(";"):
        parts = block.split("#")
        if len(parts) < 8 or not parts[1]:
            continue
        country = parts[2]
        feature_id = parts[7] or f"{parts[1]}|{country}"
        out.setdefault(
            feature_id,
            Location(
                id=feature_id,
                name=parts[1],
                country_code=country,
                adm1=parts[3],
                lat=_float(parts[5]),
                lon=_float(parts[6]),
            ),
        )
    return list(out.values())


def parse_row(row: list[str]) -> GkgRecord | None:
    if len(row) < _MIN_COLUMNS or not row[_URL].startswith("http"):
        return None
    try:
        published_at = datetime.strptime(row[_DATE], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None

    tone = row[_TONE].split(",")
    tone += [""] * (7 - len(tone))
    word_count = _float(tone[6])

    return GkgRecord(
        record_id=row[_ID],
        url=row[_URL],
        source=row[_SOURCE],
        published_at=published_at,
        tone=_float(tone[0]),
        positive=_float(tone[1]),
        negative=_float(tone[2]),
        polarity=_float(tone[3]),
        word_count=int(word_count) if word_count is not None else None,
        themes=_themes(row[_THEMES]),
        locations=_locations(row[_LOCATIONS]),
        persons=_names(row[_PERSONS]),
        organizations=_names(row[_ORGS]),
    )


def is_relevant(record: GkgRecord, country_codes: set[str], domain_suffixes: tuple[str, ...]) -> bool:
    if domain_suffixes and record.source.lower().endswith(domain_suffixes):
        return True
    return any(loc.country_code in country_codes for loc in record.locations)


def iter_records(zip_bytes: bytes) -> Iterator[GkgRecord]:
    """Yield parsed records from a downloaded .gkg.csv.zip file."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        with zf.open(zf.namelist()[0]) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
            reader = csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE)
            for row in reader:
                record = parse_row(row)
                if record is not None:
                    yield record
