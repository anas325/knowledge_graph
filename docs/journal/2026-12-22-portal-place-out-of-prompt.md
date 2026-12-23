# Keep the portal's place out of the prompt

**Date:** 2026-12-22. **Commit:** `49378ed`. **Version:** award-v4.

**Decision.** The prompt no longer gives the model the portal's place of execution. It asks for the commune,
arrondissement or douar named in the notice.

**Why.** Given the portal's province, models copied it instead of reading the commune.

**Result.** On 10 test notices, places more precise than the province went from 0 to 5.

**Later.** The portal's place is used again since `4629a1f`, but in the matching code as a last resort, never
in the prompt. See [Where a tender's place comes from](2026-12-23-place-fallbacks.md).
