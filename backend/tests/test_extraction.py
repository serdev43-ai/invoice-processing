import json

import anthropic
import httpx2
import pytest

from app.extraction.claude import ClaudeExtractor, TemporaryFailure
from app.extraction.service import ExtractionFailed, extract
from app.reading.words import DocumentText

GOOD = {
    "document_type": "invoice", "supplier_name": "Oak", "supplier_tax_id": None, "number": "7", "issue_date": "2026-02-24",
    "currency": "GBP", "subtotal": None, "vat_amount": None, "total": "10.00", "items": [],
}  # fmt: skip


def claude(*answers):
    """The real SDK with canned HTTP answers. Returns the extractor and the list of sent requests."""
    queue, sent = list(answers), []

    def handle(request):
        sent.append(json.loads(request.content))
        answer = queue.pop(0)
        if isinstance(answer, int):
            return httpx2.Response(
                answer, json={"type": "error", "error": {"type": "overloaded_error", "message": "-"}}
            )
        stop_reason, text = answer
        message = {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": stop_reason,
            "stop_sequence": None, "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }  # fmt: skip
        return httpx2.Response(200, json=message)

    client = anthropic.Anthropic(
        api_key="test", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handle))
    )
    return ClaudeExtractor("test", "claude-opus-5-6", client), sent


def test_valid_answer_is_accepted():
    extractor, sent = claude(("end_turn", json.dumps(GOOD)))
    result = extract(extractor, DocumentText())
    assert (result.attempts, str(result.data.total)) == (1, "10.00")
    assert sent[0]["output_config"]["format"]["type"] == "json_schema"


def test_model_is_told_about_its_mistake():
    extractor, sent = claude(("end_turn", json.dumps(GOOD | {"total": "ten"})), ("end_turn", json.dumps(GOOD)))
    assert extract(extractor, DocumentText()).attempts == 2
    assert "rejected: total:" in sent[1]["messages"][0]["content"]


def test_document_goes_to_a_person_after_three_bad_answers():
    extractor, sent = claude(("max_tokens", "{"), ("refusal", ""), ("end_turn", "not json"))
    with pytest.raises(ExtractionFailed, match="not valid JSON"):
        extract(extractor, DocumentText())
    assert len(sent) == 3


def test_outage_is_not_treated_as_a_bad_answer():
    extractor, sent = claude(529)
    with pytest.raises(TemporaryFailure):
        extract(extractor, DocumentText())
    assert len(sent) == 1
