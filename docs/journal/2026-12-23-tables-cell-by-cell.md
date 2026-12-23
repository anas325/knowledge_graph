# Read tables cell by cell

**Date:** 2026-12-23. **Commit:** `f3d3b8b`. **Versions:** award-v6 and v7, OCR `cells`.

**Decision.** Find the ruled grid with OpenCV, run Tesseract on each cell and store labelled `[TABLE ROW]`
lines before the page text. Ignore a PDF text layer that sits over a full-page image.

**Why.** Winner and amount sit in a table, and Tesseract mixed up or dropped its cells. Of 41 awarded notices
without a reliable winner and amount, 13 had also skipped Tesseract because of a text layer, in most cases the
scanner's own poor OCR. At least 13 were failed tenders counted as awards.

**Result.** Winner + amount grounded: 135/176 (77%) on v5 to 159/161 (99%) on v7. All 135 kept a grounded
value. Some v5 values that counted as good were wrong: TGCC's contract is 1 824 389 485,20 DH, not 824 389 485,20.

**Tried or set aside**

- Tesseract's other layout modes barely helped.
- A vision model reading the page image was not tried: its answers are harder to check against a text.

**Limits.** Pages with open borders or very faint lines may still give no table. Adds
`opencv-python-headless`. `--fix-rotation` was removed, since every page is now checked for rotation.
