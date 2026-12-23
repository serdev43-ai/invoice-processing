"""Export of approved invoices to Google Sheets with a service account."""

from datetime import UTC, datetime
from typing import Any

from google.auth.transport.requests import AuthorizedSession
from google.oauth2.service_account import Credentials
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document, Event, Invoice

API = "https://sheets.googleapis.com/v4/spreadsheets"
HEADER = [
    "ID", "Type", "Supplier", "Tax ID", "Number", "Date", "Currency", "Subtotal", "VAT", "Total", "Approved by",
]  # fmt: skip


def make_http() -> Any:
    credentials = Credentials.from_service_account_file(
        str(settings().google_credentials_file), scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    return AuthorizedSession(credentials)


def export_invoice(session: Session, document: Document, http: Any = None) -> None:
    http = http or make_http()
    invoice = session.get_one(Invoice, document.id)
    url = f"{API}/{settings().google_sheet_id}/values"

    response = http.get(f"{url}/A:A", timeout=30)
    response.raise_for_status()
    ids = [str(row[0]) for row in response.json().get("values", []) if row]
    # The job may be repeated after a lost response, so look before adding a row.
    if str(invoice.document_id) not in ids:
        rows = [] if ids else [HEADER]
        rows.append(
            [
                invoice.document_id,
                invoice.document_type,
                invoice.supplier_name,
                invoice.supplier_tax_id or "",
                invoice.number,
                invoice.issue_date.isoformat(),
                invoice.currency,
                *(
                    None if value is None else float(value)
                    for value in (invoice.subtotal, invoice.vat_amount, invoice.total)
                ),
                invoice.approved_by,
            ]
        )
        # RAW: a supplier name that looks like a formula must stay text.
        response = http.post(
            f"{url}/A1:append",
            params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
            json={"values": rows},
            timeout=30,
        )
        response.raise_for_status()
    document.exported_at = datetime.now(UTC)
    session.add(Event(document_id=document.id, kind="exported"))
