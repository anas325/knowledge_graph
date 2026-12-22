# Tender amounts missing or not found in the text

**Status:** open (2026-12-22).

On the 50-notice award-v4 sample (Nemotron), 11 of 42 awarded notices have no grounded amount:

- No amount returned (8): 22/CN/2026, 05/2026, 06/2026/CTKRIDID, 54/NARSA/2026, SAPSB/14/2026,
  29/2026/SOREC, 64/2026/SOREC, 19/DPCR/ANP/2026.
- Amount not found in the text (3): 162/2026/GST_CS (327 240), 09/2026/DRCACS (330 636),
  08/2026/DRCACS (462 308,40). Possibly OCR damage to the digits.

**Next step.** Read these notices' text (`tender_document_text`) to see whether the amount is
absent, garbled by OCR, or written in a format `text_amounts()` in `Pipelines/tenders/extract.py`
does not parse.
