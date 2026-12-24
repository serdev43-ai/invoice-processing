"""Records what the pipeline really reads from the demo documents, for the page that works without a server.

docker compose run --rm -v ./frontend/src/demo:/out tests python /eval/record_demo.py /out
"""

import io
import json
import sys
import time
from pathlib import Path

from PIL import Image

from app.config import settings
from app.extraction.service import make_extractor
from app.pipeline import analyse
from app.reading.reader import read_document

VIEW_WIDTH = 1100


def record(path: Path, pages: Path) -> dict:
    extractor = make_extractor(settings())
    started = time.perf_counter()
    read = read_document(path.read_bytes(), settings().max_pages)
    analysis = analyse(read, extractor, settings().review_threshold)
    elapsed = round((time.perf_counter() - started) * 1000)
    for number, data in enumerate(read.images, start=1):
        image = Image.open(io.BytesIO(data)).convert("RGB")
        image.thumbnail((VIEW_WIDTH, VIEW_WIDTH * 4))
        image.save(pages / f"{path.stem}-{number}.webp", quality=70, method=6)
    return {
        "file_name": path.name,
        "data": analysis.data,
        "fields": analysis.fields,
        "checks": analysis.checks,
        "pages": len(read.images),
        "used_ocr": read.text.used_ocr,
        "extractor": extractor.name,
        "attempts": analysis.attempts,
        "processing_ms": elapsed,
    }


def main() -> None:
    target = Path(sys.argv[1])
    pages = target / "pages"
    pages.mkdir(exist_ok=True)
    documents = [record(path, pages) for path in sorted(settings().samples_dir.glob("*.*"))]
    (target / "documents.json").write_text(json.dumps(documents, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(documents)} documents, {sum(item['pages'] for item in documents)} pages")


if __name__ == "__main__":
    main()
