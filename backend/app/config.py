from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_ignore_empty=True)

    database_url: str = "postgresql+psycopg://invoices:invoices@db:5432/invoices"
    data_dir: Path = Path("/data")
    # Docker mounts the eval set at /eval; override with SAMPLES_DIR when running outside docker.
    samples_dir: Path = Path("/eval/documents")

    admin_email: str = "accountant@example.test"
    admin_password: str = "demo-password"
    session_secure_cookie: bool = False
    demo_mode: bool = True

    llm_driver: str = "mock"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"

    # Fields below this confidence send the document to manual review.
    review_threshold: float = 0.9
    max_file_mb: int = 15
    max_pages: int = 10

    imap_host: str = "greenmail"
    imap_port: int = 3143
    imap_ssl: bool = False
    imap_username: str = "invoices@example.test"
    imap_password: str = "demo"
    imap_poll_seconds: int = 10

    google_sheet_id: str = ""
    google_credentials_file: Path = Path("/secrets/google.json")


@lru_cache
def settings() -> Settings:
    return Settings()
