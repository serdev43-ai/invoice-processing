"""Runs once before the other services: database schema and demo documents."""

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from app.config import settings
from app.db import new_session
from app.documents import receive
from app.main import session_key
from app.models import Document

# The rest is left for the "Try it" list.
DEMO_NUMBERS = ("01", "02", "03", "05", "06", "07", "10", "12", "14", "16", "18", "20")


def main() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    session_key()
    if not settings().demo_mode:
        return
    with new_session() as session:
        if session.scalar(select(func.count()).select_from(Document)):
            return
        for path in sorted(settings().samples_dir.glob("*.*")):
            if path.name.startswith(DEMO_NUMBERS):
                receive(session, path.read_bytes(), path.name, "sample")


if __name__ == "__main__":
    main()
