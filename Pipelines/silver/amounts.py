"""How far an extracted award amount can be trusted, and the few repairs that need no new reading.

"Grounded" in tenders/extract.py only says the number is somewhere in the OCR text. Here each amount gets a status:

- confirmed:      read by hand on the scan, or found by both OCR readings, or by two publications of the tender
- single_reading: found once; probably right, check the scan before relying on it
- rejected:       shown to be wrong or implausible; the amount is emptied and the original kept in amount_bronze
- missing:        nothing was read
"""

import re
from dataclasses import dataclass

from tenders.extract import amount_grounded

CONFIRMED, SINGLE, REJECTED, MISSING = "confirmed", "single_reading", "rejected", "missing"
MIN_PLAUSIBLE = 10_000            # MAD: below this, digits were lost ("5.961.600,00" read as 5 961.60)
MAX_WITHOUT_AGREEMENT = 1e9       # MAD: above this, one reading is not enough

# Tesseract writes the groups of a number right to left on an Arabic line: 10 988 856,00 -> "856,00 988 10".
_REVERSED = re.compile(r"(?<![\d.,])(\d{3})[.,](\d{2})((?: \d{3})*) (\d{1,3})(?![\d.,])")
# "15/02/2024 10:00" reads as the number 202 410 once the marks are dropped.
_DATE_TIME = re.compile(r"\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{4}(?:\s*[àaÀ]?\s*\d{1,2}\s*(?:[:hH]\s*\d{0,2}|heures?))?")


_SEP = r"[ .,'’\u00a0\u202f]{0,3}"


@dataclass
class Amount:
    value: float | None
    status: str
    rule: str


def mostly_arabic(text: str) -> bool:
    return len(re.findall(r"[\u0600-\u06ff]", text)) > len(re.findall(r"[A-Za-z]", text))


def reversed_amount(amount: float, text: str) -> float | None:
    """The real amount when `amount` is a number whose groups were written in reverse; else None."""
    for m in _REVERSED.finditer(text):
        first, cents, middle, last = m.group(1), m.group(2), m.group(3).split(), m.group(4)
        if abs(float(first + cents + "".join(middle) + last) - amount) < 1:
            return float(last + "".join(reversed(middle)) + first + "." + cents)
    return None


def groups_unclear(amount: float, text: str) -> bool:
    """43 894 800 read from "438 948 00": the last two digits stand apart like cents, so it may be 100 times too large."""
    digits = str(int(amount))
    if len(digits) < 6 or not digits.endswith("00") or amount % 1:
        return False

    def grouped(d: str, end: str) -> list[str]:
        r = len(d) % 3
        groups = [d[:r]] * (r > 0) + re.findall("...", d[r:])
        return re.findall(r"(?<!\d)" + _SEP.join(groups) + end + r"(?!\d)", text)

    as_cents = any(re.search(r"\D", x) for x in grouped(digits[:-2], r"[ .,']*00"))
    as_whole = any(re.search(r"\D\d{3}$", x) for x in grouped(digits, ""))
    return as_cents and not as_whole


def judge(lot: dict, text: str, by_hand: float | None = None) -> Amount:
    """Status of one awarded lot's amount, from that notice alone (first rule that applies)."""
    a = lot["amount_mad"]
    if by_hand:
        return Amount(by_hand, CONFIRMED, "read_on_scan")
    if not a:
        return Amount(None, MISSING, "other_currency" if lot.get("amount_other_currency") else "not_read")
    if mostly_arabic(text) and (fixed := reversed_amount(a, text)):
        return Amount(fixed, SINGLE, "arabic_order")
    if not amount_grounded(a, text):
        return Amount(None, REJECTED, "not_in_text")
    if not amount_grounded(a, _DATE_TIME.sub(" | ", text)):
        return Amount(None, REJECTED, "made_from_date")
    if groups_unclear(a, text):
        return Amount(None, REJECTED, "digit_groups_unclear")
    if a < MIN_PLAUSIBLE:
        return Amount(None, REJECTED, "too_small")
    if lot.get("amount_readings_agree"):
        return Amount(a, CONFIRMED, "both_readings")
    if a > MAX_WITHOUT_AGREEMENT:
        return Amount(None, REJECTED, "too_large_for_one_reading")
    return Amount(a, SINGLE, "one_of_two_readings" if lot.get("amount_readings_agree") is False else "no_table_to_compare")


def reconcile(mine: Amount, others: list[Amount]) -> Amount:
    """Compare with the same lot in other publications of the tender (different files only)."""
    if mine.rule == "read_on_scan":
        return mine
    hand = [o for o in others if o.rule == "read_on_scan"]
    if hand:
        return Amount(hand[0].value, CONFIRMED, "read_on_scan_of_repeat")
    others = [o for o in others if o.value]
    if not mine.value:
        return Amount(others[0].value, SINGLE, "from_repeat_publication") if others else mine
    if any(abs(o.value - mine.value) >= 0.011 for o in others):
        return Amount(mine.value, SINGLE, "publications_disagree")
    if others and mine.status != CONFIRMED:
        return Amount(mine.value, CONFIRMED, "same_in_repeat_publication")
    return mine
