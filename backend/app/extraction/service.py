from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import ValidationError

from app.config import Settings
from app.extraction.claude import ClaudeExtractor, UnusableAnswer
from app.extraction.mock import MockExtractor
from app.extraction.schema import InvoiceData
from app.reading.words import DocumentText

MAX_ATTEMPTS = 3


class Extractor(Protocol):
    name: str

    def extract(self, document: DocumentText, feedback: str | None = None) -> dict[str, Any]: ...


class ExtractionFailed(Exception):
    """No valid answer after all attempts. A person has to fill in the form."""

    def __init__(self, reason: str, attempts: int) -> None:
        super().__init__(reason)
        self.attempts = attempts


@dataclass
class Extraction:
    data: InvoiceData
    attempts: int


def make_extractor(settings: Settings) -> Extractor:
    if settings.llm_driver == "claude":
        return ClaudeExtractor(settings.anthropic_api_key, settings.anthropic_model)
    if settings.llm_driver == "mock":
        return MockExtractor()
    raise ValueError(f"Unknown LLM_DRIVER: {settings.llm_driver}")


def extract(extractor: Extractor, document: DocumentText) -> Extraction:
    """Asks the model and validates the answer. After a mistake the model is told what was wrong."""
    feedback = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            answer = extractor.extract(document, feedback)
            return Extraction(InvoiceData.model_validate(answer), attempt)
        except UnusableAnswer as error:
            feedback = str(error)
        except ValidationError as error:
            feedback = "; ".join(
                f"{'.'.join(map(str, problem['loc']))}: {problem['msg']}" for problem in error.errors()[:5]
            )
    raise ExtractionFailed(feedback or "no answer", MAX_ATTEMPTS)
