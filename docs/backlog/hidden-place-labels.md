# Tenders hidden by the portal's place filter

**Status:** not started (found 2026-12-23, `docs/benchmark/web-comparison-2026-12-23.md`).

**Problem.** `tenders.upcoming` searches by the nine province codes in `config/tenders.yaml`. Some buyers' notices carry other labels
("Province de Berrechid", "Province d'El Jadida", "Préfecture de Mohammadia", "Sidi Bennour") that these codes do not return. The
portal's place selector offers no other code for them.

**Size.** On 2026-12-23 a search with no place found 1,041 open works notices nationwide. It held all 127 of ours, plus 11 in the
region that we lacked: 1066455, 1067028, 1067261, 1067747, 1070108, 1070395, 1071834, 1071991, 1072584, 1074644, 1074842. (1076207 was
also new, but only because it was published after our run.) Notices whose card names no province were not looked for.

**Likely fix.** Search with no place and keep the cards whose place names one of our provinces. It took 197 seconds.

**Also check.** `tenders.pipeline` uses the same codes for award results, so the award sample probably has the same gap; not measured.

**Related.** The detail page has a yes/no field, "Réservé à la TPE et PME...". It is stored in `detail_html` but not parsed.
