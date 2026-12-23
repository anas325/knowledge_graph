# Tender places that are also a province name

**Status:** open (2026-12-23). The buyer / "ville de" rule is in, but it changed nothing on the sample.

**Problem.** Tender notices often give a place that is both a province and its main town:
Benslimane, El Jadida, Mohammedia. `seed/match.py` reports these as `province_only` unless the
province is a single commune (Casablanca), the buyer is the town's own commune, or the text says
"commune de X" / "ville de X". On the 199-notice award-v5 sample (Nemotron), 23 of 176 awarded
notices stop here.

**Tried (2026-12-23).** Buyer-is-the-town's-commune and "commune/ville de X" in the text: 0 of the
23 change. None of these buyers is a commune (they are SNTL, SOREC, customs, ministries, ONEE), and
no text uses those phrases.

**What the 23 actually say.** Mostly a facility in the town: "Centre Logistique SNTL de
Mohammedia", "hippodrome d'El Jadida", "Institut de Formation Douanière à Benslimane",
"Académie de Sécurité Routière de Benslimane". A rule "facility de/à <town> in the object, not
preceded by province/préfecture" would match most of them. Exceptions to handle: "PROVINCE DE
BENSLIMANE" (Grand Stade lots), "PROVINCE DE NOUACEUR", a club name ("Difaa Hassani El Jadidi"),
and one where the model answered El Jadida but the object names the Laghdira industrial park.

**Where.** `_match_one()` in `Pipelines/seed/match.py` (the `province` branch).
