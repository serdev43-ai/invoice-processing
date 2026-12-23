"""Takes jobs from PostgreSQL one at a time. Several workers can run side by side."""

import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import storage
from app.config import settings
from app.db import new_session
from app.documents import store_analysis, store_failure
from app.extraction.service import ExtractionFailed, Extractor, make_extractor
from app.models import Document, Job, Status
from app.pipeline import analyse
from app.reading.reader import UnreadableDocument, read_document
from app.sheets import export_invoice

log = logging.getLogger("worker")

MAX_ATTEMPTS = 3
RETRY_SECONDS = 20
# A job that is locked for longer belongs to a worker that was killed.
LOCK_TIMEOUT = timedelta(minutes=15)


def claim(session: Session) -> Job | None:
    now = datetime.now(UTC)
    job = session.scalars(
        select(Job)
        .where(
            Job.failed_at.is_(None),
            Job.run_at <= now,
            or_(Job.locked_at.is_(None), Job.locked_at < now - LOCK_TIMEOUT),
        )
        .order_by(Job.run_at, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if job:
        job.locked_at = now
        # Counted before the work starts, so a file that kills the worker is not tried forever.
        job.attempts += 1
        session.commit()
    return job


def process_document(session: Session, document: Document, extractor: Extractor) -> None:
    if document.status != Status.QUEUED:
        return
    started = time.perf_counter()
    document.extractor = extractor.name
    try:
        read = read_document(storage.read_original(document.sha256), settings().max_pages)
        storage.save_pages(document.sha256, read.images)
        document.pages = len(read.images)
        document.used_ocr = read.text.used_ocr
        store_analysis(session, document, analyse(read, extractor, settings().review_threshold))
    except (UnreadableDocument, ExtractionFailed) as error:
        document.attempts = getattr(error, "attempts", 0)
        store_failure(session, document, str(error))
    document.processing_ms = round((time.perf_counter() - started) * 1000)


def run_job(session: Session, job: Job, extractor: Extractor) -> None:
    job_id, document_id = job.id, job.document_id
    try:
        if job.attempts > MAX_ATTEMPTS:
            raise RuntimeError("The worker stopped while processing this file")
        document = session.get_one(Document, document_id)
        if job.kind == "process":
            process_document(session, document, extractor)
        else:
            export_invoice(session, document)
        session.delete(job)
        session.commit()
    except Exception as error:
        session.rollback()
        log.exception("Job %s failed", job_id)
        job = session.get_one(Job, job_id)
        job.locked_at = None
        job.error = f"{type(error).__name__}: {error}"[:500]
        if job.attempts < MAX_ATTEMPTS:
            job.run_at = datetime.now(UTC) + timedelta(seconds=RETRY_SECONDS * 2 ** (job.attempts - 1))
        elif job.kind == "process":
            store_failure(session, session.get_one(Document, document_id), str(error))
            session.delete(job)
        else:
            job.failed_at = datetime.now(UTC)
        session.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    extractor = make_extractor(settings())
    log.info("Started, extractor: %s", extractor.name)
    while True:
        with new_session() as session:
            job = claim(session)
            if job:
                run_job(session, job, extractor)
        if not job:
            time.sleep(1)


if __name__ == "__main__":
    main()
