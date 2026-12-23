import csv
import io
import subprocess

import numpy as np
from PIL import Image, ImageFilter

from app.reading.words import Word

LANGUAGES = "ukr+eng+deu+pol"
TIMEOUT_SECONDS = 90
OCR_WIDTH = 2200
NOISE_LIMIT = 4


def recognise(image: Image.Image) -> list[Word]:
    buffer = io.BytesIO()
    image.save(buffer, "PNG", compress_level=1)
    process = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", LANGUAGES, "--dpi", "300", "--psm", "6", "tsv"],
        input=buffer.getvalue(),
        capture_output=True,
        check=True,
        timeout=TIMEOUT_SECONDS,
    )
    words = []
    for row in csv.DictReader(io.StringIO(process.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row["text"] or "").strip(" |[]_—")
        confidence = float(row["conf"])
        if not text or confidence < 10:
            continue
        left, top = int(row["left"]), int(row["top"])
        words.append(
            Word(
                text,
                left / image.width,
                top / image.height,
                (left + int(row["width"])) / image.width,
                (top + int(row["height"])) / image.height,
                round(confidence / 100, 3),
            )
        )
    return words


def clean_photo(image: Image.Image) -> Image.Image:
    """Evens out shadows, straightens the page and scales it to the size Tesseract reads best."""
    grey = image.convert("L")
    noisy = _noise(grey) > NOISE_LIMIT
    scale = OCR_WIDTH / grey.width
    grey = grey.resize((OCR_WIDTH, round(grey.height * scale)), Image.Resampling.LANCZOS)

    background = grey.resize((grey.width // 8, grey.height // 8)).filter(ImageFilter.MedianFilter(9))
    background = background.filter(ImageFilter.GaussianBlur(8)).resize(grey.size)
    flat = np.asarray(grey, dtype=np.float32) / np.maximum(np.asarray(background, dtype=np.float32), 1)
    grey = Image.fromarray((np.clip(flat, 0, 1) * 255).astype(np.uint8))

    angle = _skew_angle(grey)
    if abs(angle) >= 0.1:
        grey = grey.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    if noisy:
        # Only for grainy photos: on a clean page the same filter erases thin strokes.
        grey = grey.filter(ImageFilter.GaussianBlur(2))
    return grey.convert("RGB")


def _noise(grey: Image.Image) -> float:
    """Typical difference between a pixel and its neighbours, on a scale of 0 to 255."""
    pixels = np.asarray(grey, dtype=np.float32)
    smooth = np.asarray(grey.filter(ImageFilter.MedianFilter(3)), dtype=np.float32)
    return float(np.median(np.abs(pixels - smooth)))


def _skew_angle(grey: Image.Image) -> float:
    """The right angle makes text lines sharp: dark and light rows of pixels differ the most."""
    small = grey.resize((700, round(grey.height * 700 / grey.width)))
    ink = Image.fromarray((np.asarray(small) < 160).astype(np.uint8) * 255)

    def sharpness(angle: float) -> float:
        profile = np.asarray(ink.rotate(angle), dtype=np.float32).sum(axis=1)
        return float(((profile[1:] - profile[:-1]) ** 2).sum())

    rough = max(np.arange(-8, 8.1, 1.0), key=sharpness)
    return float(max(np.arange(rough - 0.8, rough + 0.81, 0.2), key=sharpness))
