# Where a tender's place comes from

**Date:** 2026-12-23. **Commits:** `4629a1f`, `94b725d`.

**Decision.** When the extracted place gives no commune, use the best evidence left, in this order: a listed
facility, a commune named in the notice, the buyer if it is a commune, the province named in the notice, then
the portal's place of execution. The portal counts only when it gives one province and the title names no
other. `Match.how` records which was used.

**Why.** After the table fix, missing places were what kept the sample under the gate (78%, needs 80%).

**Result.** Gate 125/161 (78%) to 144/161 (89%) on award-v7; no existing match changed. The gate is also
reported without portal-only places, because that evidence is weaker (131/161, 81%, on v8).

**Also decided**

- Works over several provinces keep no single place; we don't guess.
- A loosely similar name is not accepted in another province: "Ouled Ziane", a Casablanca bus station, had
  matched "Ouled Zidane" in Berrechid.
- Parc des Expositions Mohammed VI stays at province level (El Jadida): no source found states its commune.

**Limits.** The rules were written while looking at this sample. The model names places a little differently
on each run, which moves the gate by a notice or two.
