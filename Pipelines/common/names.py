"""Name normalization shared by every pipeline, so the same entity gets the same graph key."""

import unicodedata


def normalize_name(name: str) -> str:
    """ASCII-folded, lowercased, whitespace-collapsed key, e.g. 'Attijariwafa  Bank' -> 'attijariwafa bank'."""
    nfkd = unicodedata.normalize("NFKD", name)
    folded = "".join(c for c in nfkd if not unicodedata.combining(c))
    return " ".join(folded.lower().split())
