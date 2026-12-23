"""Finds every extracted value in the document.

A value that is not there was misread or invented. A value that is there gets a position for the
review screen and the confidence of OCR for exactly these words.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.extraction.mock import CURRENCIES
from app.extraction.schema import HEADER_FIELDS, REQUIRED_FIELDS, InvoiceData, Item
from app.reading.words import DocumentText, Row, Word, squash
from app.values import find_dates, parse_amount

NOT_FOUND = 0.3
FAILED_CHECK = 0.4
CONFIRMED = 0.97


@dataclass(frozen=True)
class Place:
    page: int
    words: tuple[Word, ...]

    @property
    def confidence(self) -> float:
        return min(word.confidence for word in self.words)

    @property
    def box(self) -> list[float]:
        return [
            round(min(w.x0 for w in self.words), 4),
            round(min(w.y0 for w in self.words), 4),
            round(max(w.x1 for w in self.words), 4),
            round(max(w.y1 for w in self.words), 4),
        ]


def _spans(row: Row, longest: int) -> Iterator[tuple[Word, ...]]:
    words = row.words
    for start in range(len(words)):
        for end in range(start + 1, min(start + longest, len(words)) + 1):
            yield tuple(words[start:end])


def find_text(document: DocumentText, value: str) -> Place | None:
    needle = squash(value)
    if not needle:
        return None
    for row in document.rows:
        line, owners = "", []
        for word in row.words:
            part = squash(word.text)
            line += part
            owners += [word] * len(part)
        for match in re.finditer(re.escape(needle), line):
            start, end = match.span()
            words = tuple(dict.fromkeys(owners[start:end]))
            whole = squash("".join(word.text for word in words)) == needle
            # Short numbers such as "17" would match inside almost any amount.
            if whole or len(needle) >= 5:
                return Place(row.page, words)
    return None


def find_amounts(rows: list[Row], value: Decimal) -> list[Place]:
    places = []
    for row in rows:
        for words in _spans(row, 4):
            text = " ".join(word.text for word in words)
            if re.fullmatch(r"[^\w-]*\d[\d\s.,'’]*\W*", text) and parse_amount(text) == value:
                places.append(Place(row.page, words))
                break
    return places


def find_date(document: DocumentText, value: date) -> Place | None:
    for row in document.rows:
        # The shortest span is the date itself, without the words around it.
        for words in sorted(_spans(row, 3), key=len):
            if value in find_dates(" ".join(word.text for word in words)):
                return Place(row.page, words)
    return None


def find_currency(document: DocumentText, code: str) -> Place | None:
    pattern = re.compile(CURRENCIES.get(code, rf"\b{re.escape(code)}\b"), re.IGNORECASE)
    for row in document.rows:
        for word in row.words:
            if pattern.search(word.text):
                return Place(row.page, (word,))
    return None


def find_item(document: DocumentText, item: Item) -> tuple[Place, float] | None:
    """All values of an item have to stand in one row. Also returns the OCR confidence of its text."""
    amounts = [value for value in (item.quantity, item.unit_price, item.amount) if value is not None]
    for row in document.rows:
        text = find_text(DocumentText([row]), item.description)
        if text and all(find_amounts([row], value) for value in amounts):
            return Place(row.page, tuple(row.words)), text.confidence
    return None


def rate_fields(document: DocumentText, data: InvoiceData, checks: list[dict[str, Any]]) -> dict[str, Any]:
    failed = {name for item in checks if not item["ok"] for name in item["fields"]}
    codes = {item["code"]: True for item in checks if item["code"] in ("rows_sum", "total")}
    # Several independent numbers add up. OCR mistakes do not do that by chance.
    sums_agree = "rows_sum" in codes and not any(
        not item["ok"] for item in checks if item["code"] in ("row", "rows_sum", "total")
    )
    confirmed = {"total"} | ({"subtotal", "vat_amount"} if "total" in codes else set()) if sums_agree else set()

    result = {}
    for name in HEADER_FIELDS:
        value = getattr(data, name)
        if value is None:
            if name in REQUIRED_FIELDS:
                result[name] = {"confidence": 0.0}
            continue
        if name == "issue_date":
            place = find_date(document, value)
        elif name == "currency":
            place = find_currency(document, value)
        elif isinstance(value, Decimal):
            place = (find_amounts(document.rows, value) or [None])[-1]
        else:
            place = find_text(document, value)
        result[name] = _rate(place, name in failed, name in confirmed)

    for index, item in enumerate(data.items):
        name = f"items.{index}"
        found = find_item(document, item)
        rating = _rate(found[0] if found else None, name in failed, False)
        row_checked = sums_agree and item.quantity is not None and item.unit_price is not None
        if found and row_checked:
            # Arithmetic has confirmed the numbers of the row, so only its text can be misread.
            rating["confidence"] = round(found[1], 2)
        result[name] = rating
    return result


def _rate(place: Place | None, failed: bool, confirmed: bool) -> dict[str, Any]:
    confidence = place.confidence if place else NOT_FOUND
    read = confidence
    if failed:
        confidence = min(confidence, FAILED_CHECK)
    elif place and confirmed:
        confidence = max(confidence, CONFIRMED)
    rating: dict[str, Any] = {"confidence": round(confidence, 2)}
    if failed:
        rating["read"] = round(read, 2)  # valid again as soon as the failed check is corrected
    if place:
        rating |= {"page": place.page, "box": place.box}
    return rating
