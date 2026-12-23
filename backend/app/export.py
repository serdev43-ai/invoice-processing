import csv
import io
from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.documents import money
from app.models import Invoice

INVOICE_COLUMNS = (
    "id", "type", "supplier", "tax_id", "number", "date", "currency", "subtotal", "vat", "total", "approved_by",
)  # fmt: skip
ITEM_COLUMNS = (
    "invoice_id",
    "supplier",
    "number",
    "position",
    "description",
    "quantity",
    "unit_price",
    "amount",
)


def safe(text: str | None) -> str:
    """Excel runs cells that start with these characters as formulas, and the text comes from strangers."""
    text = text or ""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def export_csv(session: Session, kind: str) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    query = select(Invoice).options(selectinload(Invoice.items)).order_by(Invoice.document_id)
    invoices = session.scalars(query)
    writer.writerow(ITEM_COLUMNS if kind == "items" else INVOICE_COLUMNS)
    for invoice in invoices:
        writer.writerows(_items(invoice) if kind == "items" else [_invoice(invoice)])
    # The mark at the start makes Excel read Cyrillic correctly.
    return "\ufeff" + buffer.getvalue()


def _invoice(invoice: Invoice) -> list[str]:
    return [
        str(invoice.document_id),
        invoice.document_type,
        safe(invoice.supplier_name),
        safe(invoice.supplier_tax_id),
        safe(invoice.number),
        invoice.issue_date.isoformat(),
        invoice.currency,
        money(invoice.subtotal),
        money(invoice.vat_amount),
        money(invoice.total),
        safe(invoice.approved_by),
    ]


def _items(invoice: Invoice) -> Iterator[list[str]]:
    for item in invoice.items:
        yield [
            str(invoice.document_id),
            safe(invoice.supplier_name),
            safe(invoice.number),
            str(item.position),
            safe(item.description),
            "" if item.quantity is None else f"{item.quantity.normalize():f}",
            "" if item.unit_price is None else f"{item.unit_price.normalize():f}",
            money(item.amount),
        ]
