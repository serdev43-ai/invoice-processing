from datetime import date

import pytest

from app.checks import run_checks
from app.evidence import rate_fields
from app.extraction.schema import InvoiceData
from app.reading.words import DocumentText, Word, build_rows


def invoice(**changes):
    values = {
        "document_type": "invoice",
        "supplier_name": "Oak Street Printing",
        "supplier_tax_id": "GB556677889",
        "number": "OSP-7741",
        "issue_date": "2026-02-24",
        "currency": "GBP",
        "subtotal": "30.00",
        "vat_amount": "6.00",
        "total": "36.00",
        "items": [
            {"description": "Poster", "quantity": "2", "unit_price": "10.00", "amount": "20.00"},
            {"description": "Card", "quantity": "1", "unit_price": "10.00", "amount": "10.00"},
        ],
    }
    return InvoiceData.model_validate(values | changes)


def failed(data):
    return {item["code"] for item in run_checks(data, today=date(2026, 3, 1)) if not item["ok"]}


def test_correct_document_passes():
    assert failed(invoice()) == set()


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"subtotal": "31.00", "total": "37.00"}, "rows_sum"),
        ({"total": "63.00"}, "total"),
        ({"number": None}, "missing"),
        ({"issue_date": "2062-02-24"}, "date"),
        ({"items": []}, "no_items"),
        ({"items": [{"description": "Poster", "quantity": "3", "unit_price": "10.00", "amount": "20.00"}]}, "row"),
    ],
)
def test_mistakes_are_found(changes, code):
    assert code in failed(invoice(**changes))


def test_prices_with_vat_included_are_correct():
    assert failed(invoice(subtotal=None, vat_amount="5.00", total="30.00")) == set()


def words(*lines, confidence=0.95):
    result = []
    for y, line in enumerate(lines):
        x = 0.1
        for part in line.split():
            width = 0.01 * len(part)
            result.append(Word(part, x, 0.1 + y * 0.03, x + width, 0.115 + y * 0.03, confidence))
            x += width + 0.005
    return result


LINES = (
    "Invoice OSP-7741 24.02.2026",
    "Oak Street Printing GB556677889",
    "Poster 2 10.00 20.00",
    "Card 1 10.00 10.00",
    "Subtotal 30.00",
    "VAT 6.00",
    "Total 36.00 GBP",
)


def rate(data, confidence=0.95):
    document = DocumentText(build_rows(words(*LINES, confidence=confidence), 1, 1.4))
    return rate_fields(document, data, run_checks(data, today=date(2026, 3, 1)))


def test_every_value_gets_a_position():
    ratings = rate(invoice())
    assert all(rating["box"] and rating["confidence"] >= 0.9 for rating in ratings.values())
    assert len(ratings) == 10


def test_invented_value_gets_low_confidence():
    rating = rate(invoice(supplier_name="Oak Street Holding"))["supplier_name"]
    assert rating == {"confidence": 0.3}


def test_matching_sums_confirm_badly_read_numbers_but_not_text():
    ratings = rate(invoice(), confidence=0.6)
    assert ratings["total"]["confidence"] == 0.97
    assert ratings["supplier_name"]["confidence"] == 0.6
