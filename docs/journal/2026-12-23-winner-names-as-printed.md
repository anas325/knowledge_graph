# Keep winner names as printed, clean them in code

**Date:** 2026-12-23. **Commit:** the one that adds this file. **Version:** award-v9.

**Decision.** The model copies the winner as printed (`winner_printed`), and code derives the clean name. Readers
go through `settled_lots()`, which applies today's cleaning to stored results, so a cleaning fix no longer needs
a new model run. OCR letter errors are not corrected: a guess could name another company.

**Why.** The v8 prompt and code both dropped "Société", which cut "SOCIETE DE GESTION ET DES PROJETS" to
"DE GESTION ET DES PROJETS". Since only the cleaned name was stored, the word could not be recovered.

**Also changed**

- "Société"/"Sté" stays only when the rest cannot stand alone ("de", "du", "des", "générale"...). Addresses,
  quotes and unpaired brackets are removed.
- "Awarded" with neither winner nor amount becomes "unclear" and has its own line in the report.
- Provider errors (5xx, timeouts) are retried like overloads; a reached daily limit stops the run.
- Places: Roches-Noires is an alias of Asoukhour Assawda; "Conseil communal de X" and "à X, province de X" name
  the commune; when the match is a whole city, an arrondissement named in the title is used instead.
- `python -m tenders.check` compares any version with the 60 hand readings, and with another version.

**Result**

| Check | v8 | v9 |
| --- | --- | --- |
| Amounts right (60 hand-read notices, 54 awards) | 54/54 | 54/54 |
| Winner names clean (same) | 51/54 | 54/54 |
| Usable winner, amount and place (same) | 51/54 | 51/54 |
| Gate, all 215 awards | 195 (91%) | 195 (91%) |
| Gate without portal-only places | 177 (82%) | 178 (83%) |

No amount changed on the 259 notices. Eight notices with a changed name or place were compared with their scans:
all right. The other name changes only remove quotes.

**Limits**

- The 60 notices are no longer unseen: these fixes were written from their errors. The next fresh test is the
  sample of older notices in milestone 5.
- The model's place wording still varies between runs. v9 answered "Casablanca" where v8 gave the arrondissement
  (1073994), which led to the title rule above.
- v9 marked a cancelled tender as awarded (1009059); the "unclear" rule catches it, but it needs a look by hand.
