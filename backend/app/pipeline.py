"""The whole analysis of one file, without the database. The worker and the evaluation both use it."""

from dataclasses import dataclass
from typing import Any

from app.checks import run_checks
from app.evidence import rate_fields
from app.extraction.service import Extractor, extract
from app.reading.reader import ReadResult


@dataclass
class Analysis:
    data: dict[str, Any]
    fields: dict[str, Any]
    checks: list[dict[str, Any]]
    attempts: int
    needs_review: bool


def analyse(read: ReadResult, extractor: Extractor, threshold: float) -> Analysis:
    extraction = extract(extractor, read.text)
    checks = run_checks(extraction.data)
    fields = rate_fields(read.text, extraction.data, checks)
    needs_review = any(not item["ok"] for item in checks) or any(
        field["confidence"] < threshold for field in fields.values()
    )
    return Analysis(extraction.data.as_json(), fields, checks, extraction.attempts, needs_review)
