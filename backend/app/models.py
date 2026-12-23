from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012
        dict[str, Any]: JSONB(none_as_null=True),
        list[dict[str, Any]]: JSONB(none_as_null=True),
        datetime: DateTime(timezone=True),
    }


class Status(StrEnum):
    QUEUED = "queued"
    NEEDS_REVIEW = "needs_review"
    READY = "ready"
    APPROVED = "approved"
    REJECTED = "rejected"


EDITABLE = (Status.NEEDS_REVIEW, Status.READY)


class Document(Base):
    """A received file and everything known about it. The file itself is stored on disk."""

    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_status_received", "status", "received_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str]
    mime: Mapped[str]
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    source: Mapped[str]
    sender: Mapped[str | None]
    status: Mapped[str] = mapped_column(default=Status.QUEUED)
    # Grows with every change, so two people cannot overwrite each other's work.
    version: Mapped[int] = mapped_column(default=1)

    extracted: Mapped[dict[str, Any] | None]  # what the model returned, never edited
    data: Mapped[dict[str, Any] | None]  # current values, including human corrections
    fields: Mapped[dict[str, Any] | None]  # confidence and position in the document, by field
    checks: Mapped[list[dict[str, Any]] | None]
    error: Mapped[str | None]
    # Supplier, number and year: finds the same invoice sent twice as different files.
    dedupe_key: Mapped[str | None] = mapped_column(index=True)

    pages: Mapped[int] = mapped_column(default=0)
    used_ocr: Mapped[bool] = mapped_column(default=False)
    extractor: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    processing_ms: Mapped[int | None]
    flagged: Mapped[bool | None]  # whether the program itself asked for a review

    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    processed_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    exported_at: Mapped[datetime | None]

    events: Mapped[list[Event]] = relationship(order_by="Event.id")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    kind: Mapped[str]
    actor: Mapped[str | None]
    details: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Invoice(Base):
    """Approved data only: what accounting may rely on."""

    __tablename__ = "invoices"

    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), primary_key=True)
    document_type: Mapped[str]
    supplier_name: Mapped[str]
    supplier_tax_id: Mapped[str | None] = mapped_column(index=True)
    number: Mapped[str]
    issue_date: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3))
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    vat_amount: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    approved_by: Mapped[str]
    approved_at: Mapped[datetime] = mapped_column(server_default=func.now())

    items: Mapped[list[InvoiceItem]] = relationship(order_by="InvoiceItem.position")


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.document_id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str]
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))


class Job(Base):
    """Queue in PostgreSQL. A job is written in the same transaction as the data it belongs to."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    attempts: Mapped[int] = mapped_column(default=0)
    run_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    locked_at: Mapped[datetime | None]
    # A job that failed for good stays here with its error until somebody retries it.
    failed_at: Mapped[datetime | None]
    error: Mapped[str | None]
