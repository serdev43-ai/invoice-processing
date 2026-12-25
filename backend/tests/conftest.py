import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.db import engine, new_session
from app.extraction.mock import MockExtractor
from app.main import create_app
from app.models import Base
from app.worker import claim, run_job

# Inside docker the eval set is mounted at /eval; outside docker it is the repo's eval/ folder.
EVAL_DIR = Path(os.environ.get("EVAL_DIR") or ("/eval" if Path("/eval").exists() else Path(__file__).resolve().parents[2] / "eval"))
SAMPLES = EVAL_DIR / "documents"
EXPECTED = json.loads((EVAL_DIR / "expected.json").read_text())


@pytest.fixture(scope="session")
def schema():
    Base.metadata.drop_all(engine())
    Base.metadata.create_all(engine())


@pytest.fixture
def session(schema, tmp_path, monkeypatch):
    monkeypatch.setattr(settings(), "data_dir", tmp_path)
    monkeypatch.setattr(settings(), "samples_dir", SAMPLES)
    with engine().begin() as connection:
        tables = ", ".join(Base.metadata.tables)
        connection.execute(text(f"truncate {tables} restart identity cascade"))
    with new_session() as session:
        yield session


@pytest.fixture
def client(session):
    with TestClient(create_app()) as client:
        yield client


@pytest.fixture
def user(client):
    credentials = {"email": settings().admin_email, "password": settings().admin_password}
    assert client.post("/api/login", json=credentials).status_code == 200
    return client


@pytest.fixture
def work(session):
    """Runs every job that is due, like the worker does."""

    def run(extractor=None):
        session.expire_all()
        while job := claim(session):
            run_job(session, job, extractor or MockExtractor())
        session.expire_all()

    return run


@pytest.fixture
def add(user, work):
    """Uploads a demo document, processes it and returns what the interface receives."""

    def upload(name):
        response = user.post("/api/documents", files={"file": (name, (SAMPLES / name).read_bytes())})
        work()
        return user.get(f"/api/documents/{response.json()['id']}").json()

    return upload
