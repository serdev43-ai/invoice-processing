"""Turns an uploaded file into page images and words with positions."""

import io
import threading
from dataclasses import dataclass

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image, ImageOps

from app.reading.ocr import clean_photo, recognise
from app.reading.words import DocumentText, Word, build_rows

MIME_BY_SIGNATURE = {
    b"%PDF-": "application/pdf",
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}
MAX_PIXELS = 60_000_000
OCR_DPI = 300
VIEW_WIDTH = 1400
# PDFium crashes the whole process when two threads use it at once.
PDFIUM = threading.Lock()


class UnreadableDocument(Exception):
    """The file is damaged, protected or too large. Trying again will not help."""


@dataclass
class ReadResult:
    text: DocumentText
    images: list[bytes]  # JPEG pages for the review screen, in the same geometry as the words


def sniff_mime(data: bytes) -> str | None:
    """The type is decided by content. File names and headers from outside are not trusted."""
    return next((mime for sign, mime in MIME_BY_SIGNATURE.items() if data.startswith(sign)), None)


def read_document(data: bytes, max_pages: int = 10) -> ReadResult:
    mime = sniff_mime(data)
    if mime is None:
        raise UnreadableDocument("Only PDF, JPEG and PNG files are supported")
    try:
        if mime != "application/pdf":
            return _read_photo(data)
        with PDFIUM:
            return _read_pdf(data, max_pages)
    except UnreadableDocument:
        raise
    except (OSError, ValueError, SyntaxError, pdfium.PdfiumError, Image.DecompressionBombError) as error:
        raise UnreadableDocument(f"The file cannot be read: {error}") from error
    except Exception as error:
        # pdfminer raises many private exception types on damaged files.
        if type(error).__module__.startswith(("pdfminer", "pdfplumber")):
            raise UnreadableDocument("The PDF is damaged or protected with a password") from error
        raise


def _read_photo(data: bytes) -> ReadResult:
    image = Image.open(io.BytesIO(data))
    _check_size(image.width, image.height)
    image = clean_photo(ImageOps.exif_transpose(image).convert("RGB"))
    words = recognise(image)
    rows = build_rows(words, 1, image.height / image.width)
    return ReadResult(DocumentText(rows, used_ocr=True), [_to_jpeg(image)])


def _read_pdf(data: bytes, max_pages: int) -> ReadResult:
    result = ReadResult(DocumentText(), [])
    renderer = pdfium.PdfDocument(data)
    try:
        if len(renderer) > max_pages:
            raise UnreadableDocument(f"The document has {len(renderer)} pages, the limit is {max_pages}")
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                width, height = float(page.width), float(page.height)
                words = [
                    Word(w["text"], w["x0"] / width, w["top"] / height, w["x1"] / width, w["bottom"] / height)
                    for w in page.extract_words()
                ]
                # A page without a text layer is a scan inside a PDF.
                is_scan = sum(len(word.text) for word in words) < 20
                scale = OCR_DPI / 72 if is_scan else VIEW_WIDTH / width
                _check_size(int(width * scale), int(height * scale))
                image = renderer[number - 1].render(scale=scale).to_pil().convert("RGB")
                if is_scan:
                    image = clean_photo(image)
                    words = recognise(image)
                    result.text.used_ocr = True
                result.text.rows += build_rows(words, number, image.height / image.width)
                result.images.append(_to_jpeg(image))
    finally:
        renderer.close()
    return result


def _check_size(width: int, height: int) -> None:
    if width * height > MAX_PIXELS:
        raise UnreadableDocument("The page is too large")


def _to_jpeg(image: Image.Image) -> bytes:
    if image.width > VIEW_WIDTH:
        image = image.resize((VIEW_WIDTH, round(image.height * VIEW_WIDTH / image.width)))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=82)
    return buffer.getvalue()
