"""Parsing of amounts and dates as people print them in Ukraine, Germany, Poland and the UK."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

MONTHS = {
    name: number
    for number, names in enumerate(
        [
            "january jan січня januar stycznia",
            "february feb лютого februar lutego",
            "march mar березня märz marca",
            "april apr квітня kwietnia",
            "may травня mai maja",
            "june jun червня juni czerwca",
            "july jul липня juli lipca",
            "august aug серпня sierpnia",
            "september sep вересня września",
            "october oct жовтня oktober października",
            "november nov листопада listopada",
            "december dec грудня dezember grudnia",
        ],
        start=1,
    )
    for name in names.split()
}

DATE = re.compile(
    r"(?P<y1>\d{4})-(?P<m1>\d{2})-(?P<d1>\d{2})"
    r"|(?P<d2>\d{1,2})[./](?P<m2>\d{1,2})[./](?P<y2>\d{4})"
    r"|(?P<d3>\d{1,2})\.?\s+(?P<m3>[^\W\d_]{3,})\.?\s+(?P<y3>\d{4})"
)
AMOUNT = re.compile(r"-?\d[\d\s.,'’]*")


def find_dates(text: str) -> list[date]:
    found = []
    for match in DATE.finditer(text):
        part = match.groupdict()
        year = part["y1"] or part["y2"] or part["y3"]
        month = part["m1"] or part["m2"] or MONTHS.get((part["m3"] or "").lower())
        day = part["d1"] or part["d2"] or part["d3"]
        try:
            found.append(date(int(year), int(month or 0), int(day)))
        except ValueError:
            continue
    return found


def parse_amount(text: str) -> Decimal | None:
    """'1 234,50', '1.234,50', '1,234.50' and '1'234.50' are all 1234.50."""
    match = AMOUNT.search(text)
    if not match:
        return None
    raw = re.sub(r"[\s'’]", "", match.group()).rstrip(".,")
    separators = [char for char in raw if char in ".,"]
    if separators:
        last = separators[-1]
        head, _, tail = raw.rpartition(last)
        # A single separator followed by three digits groups thousands: 1.234 or 1,234.
        is_group = len(tail) == 3 and len(set(separators)) == 1 and head.lstrip("-0") != ""
        raw = re.sub(r"[.,]", "", raw) if is_group else re.sub(r"[.,]", "", head) + "." + tail
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None
