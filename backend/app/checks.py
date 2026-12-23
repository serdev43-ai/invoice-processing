"""Rules that decide whether the numbers of a document can be trusted. No model is involved here."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.extraction.schema import REQUIRED_FIELDS, InvoiceData

TOLERANCE = Decimal("0.02")
MAX_AGE = timedelta(days=5 * 365)


def check(code: str, ok: bool, fields: list[str], **values: Any) -> dict[str, Any]:
    return {"code": code, "ok": ok, "fields": fields, "values": {k: str(v) for k, v in values.items()}}


def run_checks(data: InvoiceData, today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    checks = [check("missing", False, [name]) for name in REQUIRED_FIELDS if getattr(data, name) is None]

    if data.issue_date:
        ok = today - MAX_AGE <= data.issue_date <= today + timedelta(days=31)
        checks.append(check("date", ok, ["issue_date"]))

    for index, item in enumerate(data.items):
        name = f"items.{index}"
        if item.amount is None:
            checks.append(check("missing", False, [name]))
        elif item.quantity is not None and item.unit_price is not None:
            expected = (item.quantity * item.unit_price).quantize(Decimal("0.01"))
            ok = abs(expected - item.amount) <= TOLERANCE
            checks.append(check("row", ok, [name], row=index + 1, expected=expected, printed=item.amount))

    if not data.items:
        checks.append(check("no_items", False, ["items"]))
    elif all(item.amount is not None for item in data.items) and data.total is not None:
        rows = sum((item.amount or Decimal(0) for item in data.items), Decimal(0))
        # Prices in the table may already contain VAT, then the rows add up to the total.
        targets = [value for value in (data.subtotal, data.total) if value is not None]
        ok = any(abs(rows - value) <= TOLERANCE for value in targets)
        field = "total" if data.subtotal is None else "subtotal"
        checks.append(check("rows_sum", ok, [field], expected=rows, printed=targets[0]))

    if data.total is not None and data.subtotal is not None:
        expected = data.subtotal + (data.vat_amount or 0)
        ok = abs(expected - data.total) <= TOLERANCE
        checks.append(check("total", ok, ["subtotal", "vat_amount", "total"], expected=expected, printed=data.total))
    elif data.total is not None and data.vat_amount is not None:
        checks.append(check("vat", 0 <= data.vat_amount < data.total, ["vat_amount"]))

    return checks
