from pathlib import Path

from app.config import settings


def folder(sha256: str) -> Path:
    return settings().data_dir / "files" / sha256


def save_original(sha256: str, data: bytes) -> None:
    target = folder(sha256)
    target.mkdir(parents=True, exist_ok=True)
    (target / "original").write_bytes(data)


def read_original(sha256: str) -> bytes:
    return (folder(sha256) / "original").read_bytes()


def save_pages(sha256: str, images: list[bytes]) -> None:
    for number, image in enumerate(images, start=1):
        (folder(sha256) / f"page-{number}.jpg").write_bytes(image)


def page_path(sha256: str, number: int) -> Path:
    return folder(sha256) / f"page-{number}.jpg"
