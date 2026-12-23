from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extraction.schema import HEADER_FIELDS
from app.models import Document, Status

LAST_DOCUMENTS = 500


def collect(session: Session) -> dict[str, Any]:
    by_status = dict(session.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    recent = session.execute(
        select(Document.status, Document.used_ocr, Document.processing_ms, Document.flagged, Document.extracted,
               Document.data)
        .where(Document.processed_at.is_not(None))
        .order_by(Document.id.desc())
        .limit(LAST_DOCUMENTS)
    ).all()  # fmt: skip
    approved = [row for row in recent if row.status == Status.APPROVED and row.extracted]

    def typical_ms(ocr: bool) -> int | None:
        times = [row.processing_ms for row in recent if row.used_ocr is ocr and row.processing_ms is not None]
        return round(median(times)) if times else None

    return {
        "by_status": {status: by_status.get(status, 0) for status in Status},
        "processed": len(recent),
        "without_review": sum(not row.flagged for row in recent),
        "median_ms": {"pdf": typical_ms(False), "photo": typical_ms(True)},
        "approved": len(approved),
        # A value that a person did not have to change was extracted correctly.
        "unchanged": {
            name: sum(row.extracted[name] == row.data[name] for row in approved) for name in (*HEADER_FIELDS, "items")
        },
    }
