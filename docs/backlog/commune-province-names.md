# Tender places that are also a province name

**Status:** open, decided to defer (2026-12-22).

**Problem.** Tender notices often give a place that is both a province and its main town:
Benslimane, El Jadida, Mohammedia. `seed/match.py` reports these as `province_only` unless the
province is a single commune (Casablanca) or the text says "commune de X", because each of these
provinces has many communes. On the 50-notice award-v4 sample (Nemotron), 12 of 42 awarded
notices stop here; it is the largest gap in the milestone-4 gate (winner + amount + commune: 40%).

**Option.** Count a province-name place as its town when the buyer is that town's commune or
municipality, or the text says "ville de X". Gains up to 12 notices, but some links may be wrong
when the works are elsewhere in the province. Check a sample by hand before adopting it.

**Where.** `match_commune()` in `Pipelines/seed/match.py` (the `province` branch).
