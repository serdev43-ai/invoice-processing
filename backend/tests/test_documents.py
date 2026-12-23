import csv
import io
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest
from sqlalchemy import select

from app.config import settings
from app.extraction.claude import TemporaryFailure
from app.mailer import import_message
from app.models import Document, Invoice, Job
from app.sheets import export_invoice
from tests.conftest import EXPECTED, SAMPLES


def approve(user, document, **changes):
    body = {"version": document["version"], "data": document["data"]} | changes
    return user.post(f"/api/documents/{document['id']}/approve", json=body)


def export(user, kind):
    return list(csv.reader(io.StringIO(user.get(f"/api/export.csv?kind={kind}").text.lstrip("\ufeff"))))


def test_everything_needs_a_login(client):
    for path in ("documents", "documents/1", "documents/1/pages/1", "metrics", "export.csv", "samples", "me"):
        assert client.get(f"/api/{path}").status_code == 401
    assert client.post("/api/login", json={"email": settings().admin_email, "password": "no"}).status_code == 401


def test_good_document_is_approved_and_exported(user, add, session):
    document = add("01-uk-office.pdf")
    assert document["status"] == "ready"
    assert document["data"] == EXPECTED["01-uk-office.pdf"]["data"]
    assert user.get(f"/api/documents/{document['id']}/pages/1").headers["content-type"] == "image/jpeg"

    assert approve(user, document).json()["status"] == "approved"
    invoice = session.scalars(select(Invoice)).one()
    assert (str(invoice.total), len(invoice.items)) == ("6849.00", 3)
    assert export(user, "invoices")[1][2:10] == [
        "ТОВ «Паперовий Світ»", "40123456", "СФ-1024", "2026-03-05", "UAH", "5707.50", "1141.50", "6849.00",
    ]  # fmt: skip
    assert len(export(user, "items")) == 4
    assert approve(user, user.get(f"/api/documents/{document['id']}").json()).json() == {"detail": "closed"}


def test_wrong_sum_needs_a_correction_or_an_explicit_yes(user, add):
    document = add("11-pl-wrong-total.pdf")
    assert document["status"] == "needs_review"
    refused = approve(user, document)
    assert (refused.status_code, refused.json()["detail"]) == (409, "checks_failed")

    data = document["data"] | {"total": "6878.16"}
    saved = user.put(f"/api/documents/{document['id']}", json={"version": document["version"], "data": data}).json()
    assert saved["status"] == "ready"
    assert saved["fields"]["total"] == {"confidence": 1.0, "edited": True}
    change = {"field": "total", "from": "6798.46", "to": "6878.16"}
    assert saved["events"][-1]["details"] == {"changes": [change]}
    assert approve(user, saved).status_code == 200

    metrics = user.get("/api/metrics").json()
    assert (metrics["unchanged"]["total"], metrics["unchanged"]["number"], metrics["without_review"]) == (0, 1, 0)


def test_history_shows_what_was_changed_in_a_row(user, add):
    document = add("16-uk-photo-wrong-row.jpg")
    items = [document["data"]["items"][0] | {"amount": "6200"}, document["data"]["items"][1]]
    body = {"version": document["version"], "data": document["data"] | {"items": items}}
    saved = user.put(f"/api/documents/{document['id']}", json=body).json()
    change = {"field": "amount", "row": 1, "from": "6700.00", "to": "6200.00"}
    assert saved["events"][-1]["details"] == {"changes": [change]}
    assert [check["code"] for check in saved["checks"] if not check["ok"]] == ["rows_sum"]


def test_missing_required_value_cannot_be_approved(user, add):
    document = add("12-en-no-number.pdf")
    response = approve(user, document, accept_warnings=True)
    assert (response.status_code, response.json()["detail"]) == (422, "missing_fields")


def test_second_person_does_not_overwrite_the_first(user, add):
    document = add("02-en-software.pdf")
    body = {"version": document["version"], "data": document["data"] | {"number": "A-1"}}
    assert user.put(f"/api/documents/{document['id']}", json=body).status_code == 200
    assert user.put(f"/api/documents/{document['id']}", json=body).json()["detail"] == "conflict"


def test_same_file_is_accepted_once_and_same_invoice_is_reported(user, add, session, work):
    first = add("02-en-software.pdf")
    assert add("02-en-software.pdf")["id"] == first["id"]

    # The same invoice as a different file.
    copy = (SAMPLES / "02-en-software.pdf").read_bytes() + b"\n"
    created = user.post("/api/documents", files={"file": ("copy.pdf", copy)}).json()
    work()
    twin = user.get(f"/api/documents/{created['id']}").json()
    assert twin["status"] == "needs_review"
    assert twin["checks"][-1]["values"] == {"document": str(first["id"])}


def test_unsupported_and_large_files_are_refused(user, monkeypatch):
    response = user.post("/api/documents", files={"file": ("invoice.pdf", b"MZ not a pdf")})
    assert (response.status_code, response.json()["detail"]) == (422, "file_type")
    monkeypatch.setattr(settings(), "max_file_mb", 0)
    assert user.post("/api/documents", files={"file": ("a.pdf", b"%PDF-")}).status_code == 413


def test_damaged_file_waits_for_a_person(user, work):
    created = user.post("/api/documents", files={"file": ("bad.pdf", b"%PDF-1.7 broken")}).json()
    work()
    document = user.get(f"/api/documents/{created['id']}").json()
    assert document["status"] == "needs_review"
    assert document["error"]
    rejected = user.post(f"/api/documents/{document['id']}/reject", json={"version": document["version"]})
    assert rejected.json()["status"] == "rejected"


class Outage:
    name = "claude"

    def extract(self, document, feedback=None):
        raise TemporaryFailure("Claude API is unavailable")


def test_outage_is_retried_and_then_given_to_a_person(user, session, work):
    user.post("/api/samples", json={"name": "01-uk-office.pdf"})
    for attempt in (1, 2):
        work(Outage())
        job = session.scalars(select(Job)).one()
        assert (job.attempts, job.locked_at) == (attempt, None)
        assert job.run_at > datetime.now(UTC)
        job.run_at = datetime.now(UTC)
        session.commit()
    work(Outage())
    document = session.scalars(select(Document)).one()
    assert (document.status, document.error) == ("needs_review", "Claude API is unavailable")

    # The API works again: one click repeats the processing.
    user.post(f"/api/documents/{document.id}/process", json={"version": document.version})
    work()
    assert session.scalars(select(Document)).one().status == "ready"


def test_job_of_a_killed_worker_is_taken_again(user, session, work):
    user.post("/api/samples", json={"name": "01-uk-office.pdf"})
    job = session.scalars(select(Job)).one()
    job.locked_at = datetime.now(UTC)
    session.commit()
    work()
    assert session.scalars(select(Document)).one().status == "queued"
    job.locked_at = datetime.now(UTC) - timedelta(hours=1)
    session.commit()
    work()
    assert session.scalars(select(Document)).one().status == "ready"


def test_email_attachments_are_imported_once(session):
    message = EmailMessage()
    message["From"] = "Supplier <billing@supplier.test>"
    message.set_content("See attached")
    pdf = (SAMPLES / "03-de-werkzeug.pdf").read_bytes()
    message.add_attachment(pdf, maintype="application", subtype="octet-stream", filename="Рахунок.pdf")
    message.add_attachment(b"\x89PNG\r\n\x1a\nlogo", maintype="image", subtype="png", filename="logo.png")
    message.add_attachment(b"MZ", maintype="application", subtype="pdf", filename="virus.pdf")

    assert [import_message(session, message.as_bytes()) for _ in range(2)] == [1, 0]
    document = session.scalars(select(Document)).one()
    assert (document.file_name, document.sender, document.source) == ("Рахунок.pdf", "billing@supplier.test", "email")


def test_formula_in_supplier_name_is_not_executed(user, add):
    document = add("10-en-usd.pdf")
    approve(user, document, data=document["data"] | {"supplier_name": '=HYPERLINK("http://evil.test")'})
    assert export(user, "invoices")[1][2].startswith("'=")


class FakeSheet:
    def __init__(self):
        self.rows = []

    def get(self, url, **_):
        return FakeResponse({"values": [[row[0]] for row in self.rows]} if self.rows else {})

    def post(self, url, params, json, **_):
        assert params["valueInputOption"] == "RAW"
        self.rows += json["values"]
        return FakeResponse({})


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self): ...

    def json(self):
        return self.body


def test_google_sheet_gets_one_row_even_if_the_job_is_repeated(user, add, session):
    document = add("01-uk-office.pdf")
    approve(user, document)
    sheet, stored = FakeSheet(), session.get(Document, document["id"])
    for _ in range(2):
        export_invoice(session, stored, sheet)
    assert [row[0] for row in sheet.rows] == ["ID", document["id"]]
    assert sheet.rows[1][9] == 6849.0


@pytest.mark.parametrize("path", ["../../etc/passwd", "unknown.pdf"])
def test_only_listed_samples_can_be_sent(user, path):
    assert user.post("/api/samples", json={"name": path}).status_code == 404
