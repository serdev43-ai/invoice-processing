import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app import documents, metrics, storage
from app.config import settings
from app.db import get_session
from app.export import export_csv
from app.extraction.schema import InvoiceData
from app.models import Document, Status

PAGE_SIZE = 25
STATUS_CODES = {"not_found": 404, "conflict": 409, "checks_failed": 409, "closed": 409, "file_too_large": 413}

Database = Annotated[Session, Depends(get_session)]


def current_user(request: Request) -> str:
    user = request.session.get("user")
    # Compared with the settings, so a changed address ends old sessions.
    if user != settings().admin_email:
        raise HTTPException(401, "unauthenticated")
    return user


User = Annotated[str, Depends(current_user)]
public = APIRouter(prefix="/api")
private = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


class Login(BaseModel):
    email: str
    password: str


class Change(BaseModel):
    version: int


class Correction(Change):
    data: InvoiceData


class Approval(Correction):
    accept_warnings: bool = False


class Sample(BaseModel):
    name: str


class DocumentRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_name: str
    source: str
    sender: str | None
    status: str
    data: dict[str, Any] | None
    received_at: datetime


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    actor: str | None
    details: dict[str, Any] | None
    created_at: datetime


class DocumentView(DocumentRow):
    version: int
    fields: dict[str, Any] | None
    checks: list[dict[str, Any]] | None
    error: str | None
    pages: int
    used_ocr: bool
    extractor: str | None
    attempts: int
    processing_ms: int | None
    exported_at: datetime | None
    events: list[EventView]


@public.get("/health")
def health(session: Database) -> dict[str, str]:
    session.execute(text("select 1"))
    return {"status": "ok"}


@public.post("/login")
def login(credentials: Login, request: Request) -> dict[str, Any]:
    expected = settings()
    email_ok = secrets.compare_digest(credentials.email.encode(), expected.admin_email.encode())
    password_ok = secrets.compare_digest(credentials.password.encode(), expected.admin_password.encode())
    if not (email_ok and password_ok):
        raise HTTPException(401, "wrong_credentials")
    request.session["user"] = expected.admin_email
    return me(expected.admin_email)


@public.post("/logout")
def logout(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"ok": True}


@private.get("/me")
def me(user: User) -> dict[str, Any]:
    return {
        "email": user,
        "demo_mode": settings().demo_mode,
        "review_threshold": settings().review_threshold,
        "google_sheets": bool(settings().google_sheet_id),
    }


@private.get("/documents")
def list_documents(
    session: Database, status: Status | None = None, q: str = "", page: Annotated[int, Query(ge=1)] = 1
) -> dict[str, Any]:
    query = select(Document)
    if q.strip():
        pattern = "%" + q.strip().replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"
        columns = (Document.file_name, Document.data["supplier_name"].astext, Document.data["number"].astext)
        query = query.where(or_(*(column.ilike(pattern) for column in columns)))
    found = query.with_only_columns(Document.status, func.count()).group_by(Document.status)
    counts = {key: count for key, count in session.execute(found)}
    if status:
        query = query.where(Document.status == status)
    rows = session.scalars(query.order_by(Document.id.desc()).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE))
    return {
        "documents": [DocumentRow.model_validate(row) for row in rows],
        "counts": {key: counts.get(key, 0) for key in Status},
        "page_size": PAGE_SIZE,
    }


@private.post("/documents", status_code=201)
def upload(session: Database, user: User, file: UploadFile) -> dict[str, Any]:
    # One byte over the limit is enough to know that the file is too large.
    data = file.file.read(settings().max_file_mb * 1024 * 1024 + 1)
    document, created = documents.receive(session, data, Path(file.filename or "file").name, "upload", user)
    return {"id": document.id, "created": created}


@private.get("/documents/{document_id}")
def show(session: Database, document_id: int) -> DocumentView:
    document = session.get(Document, document_id)
    if document is None:
        raise documents.Rejected("not_found")
    return DocumentView.model_validate(document)


@private.get("/documents/{document_id}/pages/{number}")
def show_page(session: Database, document_id: int, number: int) -> FileResponse:
    document = session.get(Document, document_id)
    if document is None or not 1 <= number <= document.pages:
        raise documents.Rejected("not_found")
    path = storage.page_path(document.sha256, number)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@private.put("/documents/{document_id}")
def save(session: Database, user: User, document_id: int, change: Correction) -> DocumentView:
    document = documents.lock_for_change(session, document_id, change.version)
    documents.correct(session, document, change.data, user)
    return _finish(session, document)


@private.post("/documents/{document_id}/approve")
def approve(session: Database, user: User, document_id: int, change: Approval) -> DocumentView:
    document = documents.lock_for_change(session, document_id, change.version)
    documents.correct(session, document, change.data, user)
    documents.approve(session, document, user, change.accept_warnings)
    return _finish(session, document)


@private.post("/documents/{document_id}/reject")
def reject(session: Database, user: User, document_id: int, change: Change) -> DocumentView:
    document = documents.lock_for_change(session, document_id, change.version)
    documents.reject(session, document, user)
    return _finish(session, document)


@private.post("/documents/{document_id}/process")
def process_again(session: Database, user: User, document_id: int, change: Change) -> DocumentView:
    document = documents.lock_for_change(session, document_id, change.version)
    documents.process_again(session, document, user)
    return _finish(session, document)


@private.get("/export.csv")
def export(session: Database, kind: Literal["invoices", "items"] = "invoices") -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{kind}.csv"', "Cache-Control": "no-store"}
    return Response(export_csv(session, kind), media_type="text/csv; charset=utf-8", headers=headers)


@private.get("/metrics")
def show_metrics(session: Database) -> dict[str, Any]:
    return metrics.collect(session)


def _samples() -> dict[str, Path]:
    if not settings().demo_mode:
        return {}
    return {path.name: path for path in sorted(settings().samples_dir.glob("*.*"))}


@private.get("/samples")
def list_samples() -> list[str]:
    return list(_samples())


@private.post("/samples", status_code=201)
def send_sample(session: Database, sample: Sample) -> dict[str, Any]:
    path = _samples().get(sample.name)
    if path is None:
        raise documents.Rejected("not_found")
    document, created = documents.receive(session, path.read_bytes(), path.name, "sample")
    return {"id": document.id, "created": created}


def _finish(session: Session, document: Document) -> DocumentView:
    session.commit()
    session.refresh(document)
    return DocumentView.model_validate(document)


def session_key() -> str:
    """Created once and kept with the data, so a restart does not log everybody out."""
    path = settings().data_dir / "session.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_text(secrets.token_urlsafe(48))
    return path.read_text()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings().demo_mode and settings().admin_password == "demo-password":
        raise RuntimeError("Set ADMIN_PASSWORD before turning DEMO_MODE off")
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Invoice Processing", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_key(),
        session_cookie="invoices",
        max_age=12 * 3600,
        # Strict: other sites cannot send requests on behalf of the user.
        same_site="strict",
        https_only=settings().session_secure_cookie,
    )

    @app.exception_handler(documents.Rejected)
    def rejected(request: Request, error: documents.Rejected) -> JSONResponse:
        return JSONResponse({"detail": error.code}, STATUS_CODES.get(error.code, 422))

    app.include_router(public)
    app.include_router(private)
    return app
