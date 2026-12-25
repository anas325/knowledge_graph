# Errors in reading buyers' plans

**Status:** most missed lines fixed on 2026-12-25 (`plan-tables-v4`, `plan-items-v7`, `docs/journal/2026-12-25-plan-lines-missed.md`).
What is left:

- **Not read at all:** 33026 (old `.doc`) and 32158 (no contract found). 24 pages with a table still give no line (`silver.plans.pages_unread`).
- **Poor scans:** 33510 (regional utility, the main buyer of water works), 32497 and 33158 have unreliable lines.
- **Arabic scans:** about 1 contract in 20 missed, and some estimates empty because only the end of the number was read (`5 0`, `0 درهم`).
- **Quarters misread on scans** (`Aéme trimestre`, `72` for T2): the month stays empty.
- **Vague titles:** some plans name only "Acquisition" or "Travaux" (30916, 32315), so they cannot be compared with a notice.
- **Arabic plans compared with French notices:** 21 notices could not be compared. Needs a translation step.
- **33653:** the zip holds the plan in Arabic and French; the Arabic copy is kept because more of its lines were read.
- **Studies and quality control listed as works:** corrected in silver (`category_rule = own_words`), not in bronze.
