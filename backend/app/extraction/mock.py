"""Free offline replacement for the LLM: labels and table headers in four languages.

It shows the process and keeps the demo free. It is not meant for real documents: any layout
or wording that is not listed here ends up in manual review.
"""

import re
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from app.reading.words import DocumentText, Row, Segment
from app.values import find_dates, parse_amount

SUPPLIER = r"постачальник|виконавець|продавець|supplier|seller|from\b|lieferant|sprzedawca"
TAX_ID = r"(?:єдрпоу|іпн|vat id|tax id|ust-id\w*\.?|nip)\W*"
NUMBER_LABEL = r"^(?:invoice (?:no|number)|rechnungsnummer|numer faktury)\W*"
# OCR often reads № as "Мо", "Ме" or "No".
NUMBER_IN_TITLE = r"(?:рахунок|акт)\b.*?\s(?:№|[MМN][oоeе]\.?|N9|Ne)\s*(\S+)\s+від\b"
DATE_LABEL = r"invoice date|rechnungsdatum|data wystawienia|\bвід\b"
SUBTOTAL = r"без пдв\W*$|^subtotal|^nettobetrag|^razem netto"
VAT = r"пдв \d|^vat \d|^mwst|^ust\b"
TOTAL = r"всього|до сплати|^total|^gesamtbetrag|^do zap"
COLUMNS = {
    "description": r"найменування|назва|description|beschreibung|^nazwa",
    "quantity": r"кільк|к-сть|^qty|quantity|^menge|^ilo",
    "unit_price": r"^ціна|price|einzelpreis|^cena",
    "amount": r"^сума|^amount|^betrag|^warto",
}
CURRENCIES = {
    "UAH": r"грн|uah|₴",
    "EUR": r"€|\beur\b",
    "PLN": r"\bz[łlt]\b|\bpln\b",
    "GBP": r"£|\bgbp\b",
    "USD": r"\$|\busd\b",
}


def search(pattern: str, text: str) -> re.Match[str] | None:
    return re.search(pattern, text, re.IGNORECASE)


class MockExtractor:
    name = "mock"

    def extract(self, document: DocumentText, feedback: str | None = None) -> dict[str, Any]:
        rows = document.rows
        text = "\n".join(row.text for row in rows)
        supplier, tax_id = self._supplier(rows)
        totals = self._totals(rows)
        return {
            "document_type": "act" if search(r"^\W*акт\b", text) else "invoice",
            "supplier_name": supplier,
            "supplier_tax_id": tax_id,
            "number": self._number(rows),
            "issue_date": self._date(rows),
            "currency": next((code for code, sign in CURRENCIES.items() if search(sign, text)), None),
            **{key: str(value) if value is not None else None for key, value in totals.items()},
            "items": list(self._items(rows)),
        }

    @staticmethod
    def _value_after(row: Row, label: str) -> str | None:
        """The value stands after the label or in the next column."""
        for index, segment in enumerate(row.segments):
            if match := search(rf"(?:{label})\W*", segment.text):
                rest = segment.text[match.end() :].strip()
                following = row.segments[index + 1].text if index + 1 < len(row.segments) else None
                return rest or following
        return None

    def _number(self, rows: list[Row]) -> str | None:
        for row in rows:
            if match := search(NUMBER_IN_TITLE, row.text):
                return match[1]
            value = self._value_after(row, NUMBER_LABEL)
            if value and search(r"\d", value):
                return value
        return None

    def _date(self, rows: list[Row]) -> str | None:
        for row in rows:
            if search(DATE_LABEL, row.text) and (dates := find_dates(row.text)):
                return dates[0].isoformat()
        return None

    @staticmethod
    def _supplier(rows: list[Row]) -> tuple[str | None, str | None]:
        for index, row in enumerate(rows):
            for position, segment in enumerate(row.segments):
                if not search(rf"^(?:{SUPPLIER})", segment.text):
                    continue
                neighbour = row.segments[position + 1] if position + 1 < len(row.segments) else None
                if neighbour and not neighbour.text.endswith(":"):
                    name, below = neighbour, rows[index + 1 : index + 2]
                else:  # the name is under the label
                    column = [s for r in rows[index + 1 : index + 2] for s in r.segments if s.x0 < segment.x1]
                    name, below = (column[0] if column else None), rows[index + 2 : index + 3]
                tax_id = None
                for candidate in (s for r in below for s in r.segments):
                    if name and candidate.x0 < name.x1 and (found := search(TAX_ID + r"([\w-]+)", candidate.text)):
                        tax_id = found[1]
                        break
                return (name.text if name else None), tax_id
        return None, None

    @staticmethod
    def _totals(rows: list[Row]) -> dict[str, Decimal | None]:
        result: dict[str, Decimal | None] = {"subtotal": None, "vat_amount": None, "total": None}
        for row in rows:
            if len(row.segments) < 2:
                continue
            label, value = row.segments[-2].text, parse_amount(row.segments[-1].text)
            for key, pattern in (("subtotal", SUBTOTAL), ("vat_amount", VAT), ("total", TOTAL)):
                if search(pattern, label):
                    result[key] = value
                    break
        return result

    @staticmethod
    def _items(rows: list[Row]) -> Iterator[dict[str, Any]]:
        columns: dict[str, Segment] = {}
        for row in rows:
            header = {
                key: segment
                for segment in row.segments
                for key, pattern in COLUMNS.items()
                if search(pattern, segment.text)
            }
            if len(header) >= 3 and "description" in header:
                columns = header
                continue
            if not columns:
                continue
            if any(search(f"{SUBTOTAL}|{VAT}|{TOTAL}", segment.text) for segment in row.segments):
                return
            values: dict[str, str] = {}
            for segment in row.segments:
                # Text columns are aligned to the left, numbers to the right.
                key = min(
                    columns,
                    key=lambda name, s=segment: abs(
                        s.x0 - columns[name].x0 if name == "description" else s.x1 - columns[name].x1
                    ),
                )
                if segment.x1 >= columns["description"].x0:
                    values.setdefault(key, segment.text)
            if "description" in values and "amount" in values:
                numbers = {key: parse_amount(values.get(key, "")) for key in ("quantity", "unit_price", "amount")}
                yield {
                    "description": values["description"],
                    **{key: None if value is None else str(value) for key, value in numbers.items()},
                }
