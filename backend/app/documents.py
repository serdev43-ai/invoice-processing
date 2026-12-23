"""Everything that can happen to a document: received, processed, corrected, approved, rejected."""

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import storage
from app.checks import check, run_checks
from app.config import settings
from app.extraction.schema import HEADER_FIELDS, REQUIRED_FIELDS, InvoiceData
from app.models import EDITABLE, Document, Event, Invoice, InvoiceItem, Job, Status
from app.pipeline import Analysis
from app.reading.reader import sniff_mime
from app.reading.words import squash

EMPTY = InvoiceData(document_type="invoice", items=[], **dict.fromkeys(HEADER_FIELDS))


class Rejected(Exception):
    """The request cannot be carried out. The code is translated by the interface."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def receive(
    session: Session, data: bytes, file_name: str, source: str, sender: str | None = None
) -> tuple[Document, bool]:
    """Stores a file and puts it in the queue. The same file is accepted only once."""
    if len(data) > settings().max_file_mb * 1024 * 1024:
        raise Rejected("file_too_large")
    mime = sniff_mime(data)
    if mime is None:
        raise Rejected("file_type")

    sha256 = hashlib.sha256(data).hexdigest()
    storage.save_original(sha256, data)
    created = session.scalar(
        insert(Document)
        .values(file_name=file_name[:200], mime=mime, sha256=sha256, source=source, sender=sender)
        .on_conflict_do_nothing(index_elements=["sha256"])
        .returning(Document.id)
    )
    document = session.scalars(select(Document).where(Document.sha256 == sha256)).one()
    if created:
        session.add(Event(document_id=created, kind="received", details={"source": source, "sender": sender}))
        session.add(Job(kind="process", document_id=created))
    session.commit()
    return document, created is not None


def dedupe_key(data: InvoiceData) -> str | None:
    supplier = data.supplier_tax_id or data.supplier_name
    if not supplier or not data.number or not data.issue_date:
        return None
    return f"{squash(supplier)}:{squash(data.number)}:{data.issue_date.year}"


def _duplicate_check(session: Session, document: Document) -> list[dict[str, Any]]:
    if not document.dedupe_key:
        return []
    twin = session.scalar(
        select(Document.id)
        .where(
            Document.dedupe_key == document.dedupe_key,
            Document.id != document.id,
            Document.status != Status.REJECTED,
        )
        .order_by(Document.id)
        .limit(1)
    )
    return [check("duplicate", False, ["number"], document=twin)] if twin else []


def _refresh_status(document: Document) -> None:
    failed = any(not item["ok"] for item in document.checks or [])
    unsure = any(field["confidence"] < settings().review_threshold for field in (document.fields or {}).values())
    document.status = Status.NEEDS_REVIEW if failed or unsure or document.error else Status.READY


def store_analysis(session: Session, document: Document, analysis: Analysis) -> None:
    document.extracted = document.data = analysis.data
    document.fields = analysis.fields
    document.attempts = analysis.attempts
    document.error = None
    document.dedupe_key = dedupe_key(InvoiceData.model_validate(analysis.data))
    document.checks = analysis.checks + _duplicate_check(session, document)
    _refresh_status(document)
    _finish_processing(session, document)


def store_failure(session: Session, document: Document, reason: str) -> None:
    """Nothing is lost when a file cannot be read or the model is down: a person fills in the form."""
    document.data = EMPTY.as_json()
    document.extracted = None
    document.fields = {}
    document.checks = run_checks(EMPTY)
    document.error = reason[:500]
    document.status = Status.NEEDS_REVIEW
    _finish_processing(session, document)


def _finish_processing(session: Session, document: Document) -> None:
    document.flagged = document.status == Status.NEEDS_REVIEW
    document.processed_at = datetime.now(UTC)
    document.version += 1
    session.add(Event(document_id=document.id, kind="processed", details={"status": document.status}))


def lock_for_change(session: Session, document_id: int, version: int) -> Document:
    document = session.get(Document, document_id, with_for_update=True)
    if document is None:
        raise Rejected("not_found")
    if document.version != version:
        raise Rejected("conflict")
    return document


def _describe_changes(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    changes = [
        {"field": name, "from": before[name], "to": after[name]}
        for name in ("document_type", *HEADER_FIELDS)
        if before[name] != after[name]
    ]
    old, new = before["items"], after["items"]
    if len(old) != len(new):
        changes.append({"field": "items", "from": len(old), "to": len(new)})
    elif old != new:
        changes += [
            {"field": name, "row": number, "from": left[name], "to": right[name]}
            for number, (left, right) in enumerate(zip(old, new, strict=True), start=1)
            for name in ("description", "quantity", "unit_price", "amount")
            if left[name] != right[name]
        ]
    return changes


def correct(session: Session, document: Document, data: InvoiceData, actor: str) -> None:
    """Applies human corrections. Corrected values are trusted, but the sums are checked again."""
    if document.status not in EDITABLE:
        raise Rejected("closed")
    before, after = document.data or EMPTY.as_json(), data.as_json()
    changes = _describe_changes(before, after)
    if not changes:
        return

    fields = dict(document.fields or {})
    for name in HEADER_FIELDS:
        if before[name] != after[name]:
            fields[name] = {"confidence": 1.0, "edited": True}
    old_items = before["items"]
    ratings = {name: value for name, value in fields.items() if not name.startswith("items.")}
    for index, item in enumerate(after["items"]):
        # Rows can be added or removed, so a rating follows its row and not its number.
        source = old_items.index(item) if item in old_items else None
        known = fields.get(f"items.{source}")
        ratings[f"items.{index}"] = known or {"confidence": 1.0, "edited": True}

    document.data = after
    document.dedupe_key = dedupe_key(data)
    document.checks = run_checks(data) + _duplicate_check(session, document)
    failed = {name for item in document.checks if not item["ok"] for name in item["fields"]}
    document.fields = {
        name: {**rating, "confidence": rating["read"]} if "read" in rating and name not in failed else rating
        for name, rating in ratings.items()
    }
    document.error = None
    document.version += 1
    _refresh_status(document)
    session.add(Event(document_id=document.id, kind="corrected", actor=actor, details={"changes": changes}))


def approve(session: Session, document: Document, actor: str, accept_warnings: bool) -> Invoice:
    if document.status not in EDITABLE:
        raise Rejected("closed")
    data = InvoiceData.model_validate(document.data)
    if any(getattr(data, name) is None for name in REQUIRED_FIELDS):
        raise Rejected("missing_fields")
    warnings = [item["code"] for item in document.checks or [] if not item["ok"]]
    if warnings and not accept_warnings:
        raise Rejected("checks_failed")

    values = data.model_dump(exclude={"items"})
    invoice = Invoice(document_id=document.id, approved_by=actor, **values)
    invoice.items = [
        InvoiceItem(position=position, **item.model_dump()) for position, item in enumerate(data.items, start=1)
    ]
    session.add(invoice)
    _close(session, document, Status.APPROVED, actor, {"warnings": warnings})
    if settings().google_sheet_id:
        session.add(Job(kind="sheet", document_id=document.id))
    return invoice


def reject(session: Session, document: Document, actor: str) -> None:
    if document.status not in EDITABLE:
        raise Rejected("closed")
    _close(session, document, Status.REJECTED, actor, None)


def _close(session: Session, document: Document, status: Status, actor: str, details: dict[str, Any] | None) -> None:
    document.status = status
    document.closed_at = datetime.now(UTC)
    document.version += 1
    session.add(Event(document_id=document.id, kind=status, actor=actor, details=details))


def process_again(session: Session, document: Document, actor: str) -> None:
    """For a rejected document or one that failed because of an outage. Corrections are discarded."""
    if document.status in (Status.QUEUED, Status.APPROVED):
        raise Rejected("closed")
    document.status = Status.QUEUED
    document.closed_at = None
    document.version += 1
    session.add(Job(kind="process", document_id=document.id))
    session.add(Event(document_id=document.id, kind="requeued", actor=actor))


def money(value: Decimal | None) -> str:
    return "" if value is None else f"{value:.2f}"
