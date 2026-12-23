# A province counts as a place in the gate

**Date:** 2026-12-23. **Commit:** `ff4bc19`.

**Decision.** The milestone-4 gate accepts a province when the works span it or no commune is named. A fact is
linked to the most precise place its source supports. Province is a place level, not a node type. Known
facilities map to a commune through a hand-checked list with sources (`seed/facility_aliases.csv`).

**Why.** Some works cover a whole province, and some notices name no commune.

**Result.** On award-v5, gate 82/176 (47%) to 112/176 (64%). The commune-only figure, 98/176 (56%), is still
reported.

**Limits.** This changed the definition of the gate, so earlier figures do not compare.
