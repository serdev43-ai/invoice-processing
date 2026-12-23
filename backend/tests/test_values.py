from datetime import date
from decimal import Decimal

import pytest

from app.reading.words import squash
from app.values import find_dates, parse_amount


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1 234,50 грн", "1234.50"),
        ("1.234,50 €", "1234.50"),
        ("1,234.50", "1234.50"),
        ("1'234.50", "1234.50"),
        ("1.234", "1234"),
        ("0,38", "0.38"),
        ("0.125", "0.125"),
        ("-12,00", "-12.00"),
        ("£2,400.00", "2400.00"),
        ("немає", None),
    ],
)
def test_amounts(text, value):
    assert parse_amount(text) == (Decimal(value) if value else None)


@pytest.mark.parametrize(
    "text", ["2026-03-05", "05.03.2026", "05 березня 2026 р.", "5 March 2026", "5. März 2026", "5 marca 2026"]
)
def test_dates(text):
    assert find_dates(text) == [date(2026, 3, 5)]


def test_impossible_date_is_ignored():
    assert find_dates("31.02.2026") == []


def test_cyrillic_and_latin_lookalikes_are_equal():
    assert squash("СФ-1024, АВ") == squash("CФ 1024 AB")
