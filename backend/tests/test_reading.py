import pytest

from app.reading.reader import UnreadableDocument, read_document
from tests.conftest import SAMPLES


def test_photo_is_straightened_and_recognised():
    result = read_document((SAMPLES / "15-de-photo.jpg").read_bytes())
    assert result.text.used_ocr
    assert "Rechnungsnummer: | BE-20260" in result.text.text
    assert result.images[0].startswith(b"\xff\xd8\xff")


def test_second_page_of_pdf_is_read():
    result = read_document((SAMPLES / "07-en-long.pdf").read_bytes())
    assert len(result.images) == 2 and "--- page 2 ---" in result.text.text
    assert "Rolling pin" in result.text.text


@pytest.mark.parametrize("data", [b"%PDF-1.7 broken", b"\x89PNG\r\n\x1a\nbroken", b"MZ program", b""])
def test_damaged_file_gives_a_clear_error(data):
    with pytest.raises(UnreadableDocument):
        read_document(data)


def test_page_limit():
    with pytest.raises(UnreadableDocument, match="limit is 0"):
        read_document((SAMPLES / "01-uk-office.pdf").read_bytes(), max_pages=0)
