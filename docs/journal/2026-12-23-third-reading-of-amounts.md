# Read disputed amounts a third time

**Date:** 2026-12-23. **Commit:** `94b725d`. **Version:** award-v8, OCR `cells v2`.

**Decision.** When a table cell's amount is not in the whole-page text, read the cell again at 75% size. Use
that reading only if the whole page confirms it: two readings of three must agree.

**Why.** ALEQ SA (1016219) was stored as 93 281 568,94; the scan says 53 281 568,94. Tesseract read 93 at full
size and larger, and 53 when smaller, whatever the other settings.

**Result.** Of 26 disputed amounts, only ALEQ changed, to the right value. No other winner or amount changed
across the 199 notices.

**Limits.** 25 amounts are still in only one reading (24 checked and right). A digit misread the same way in
both readings is not caught.
