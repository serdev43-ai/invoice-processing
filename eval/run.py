"""Measures extraction quality on the demo documents.

docker compose run --rm tests python /eval/run.py            # free demo mode
LLM_DRIVER=claude docker compose run --rm tests python /eval/run.py   # paid, needs a key
"""

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import median

from app.config import settings
from app.extraction.schema import HEADER_FIELDS
from app.extraction.service import ExtractionFailed, make_extractor
from app.pipeline import analyse
from app.reading.reader import read_document

HERE = Path(__file__).parent
ITEM_FIELDS = ("description", "quantity", "unit_price", "amount")
FIELDS = ("document_type", *HEADER_FIELDS, *(f"items.{name}" for name in ITEM_FIELDS))


def same(expected: object, actual: object) -> bool:
    if expected is None or actual is None:
        return expected is actual
    left, right = (re.sub(r"\s+", " ", str(value)).strip().lower() for value in (expected, actual))
    try:
        return Decimal(left) == Decimal(right)
    except InvalidOperation:
        return left == right


def compare(expected: dict, actual: dict | None) -> dict[str, list[bool]]:
    """One result per header field and one per table row. A missing or extra row counts as wrong."""
    actual = actual or {"items": []}
    result = {name: [same(expected[name], actual.get(name, "missing"))] for name in FIELDS if "." not in name}
    rows, found = expected["items"], actual["items"]
    for name in ITEM_FIELDS:
        result[f"items.{name}"] = [
            index < len(rows) and index < len(found) and same(rows[index][name], found[index][name])
            for index in range(max(len(rows), len(found)))
        ]
    return result


def evaluate(name: str, expected: dict) -> dict:
    started = time.perf_counter()
    read = read_document((HERE / "documents" / name).read_bytes())
    try:
        analysis = analyse(read, make_extractor(settings()), settings().review_threshold)
        data, review = analysis.data, analysis.needs_review
    except ExtractionFailed:
        data, review = None, True
    fields = compare(expected["data"], data)
    return {
        "name": name,
        "photo": read.text.used_ocr,
        "fields": fields,
        "correct": all(all(results) for results in fields.values()),
        "review": review,
        "must_review": expected["must_review"],
        "seconds": round(time.perf_counter() - started, 2),
        "wrong": {
            key: {"expected": expected["data"].get(key), "actual": (data or {}).get(key)}
            for key, results in fields.items()
            if not all(results) and "." not in key
        },
    }


def summarise(documents: list[dict]) -> dict:
    def share(results: list[bool]) -> float | None:
        return round(100 * sum(results) / len(results), 1) if results else None

    def accuracy(name: str, photo: bool | None = None) -> float | None:
        chosen = [d for d in documents if photo is None or d["photo"] is photo]
        return share([ok for d in chosen for ok in d["fields"][name]])

    everything = [ok for d in documents for results in d["fields"].values() for ok in results]
    return {
        "driver": make_extractor(settings()).name,
        "documents": len(documents),
        "accuracy": share(everything),
        "fields": {
            name: {"all": accuracy(name), "pdf": accuracy(name, False), "photo": accuracy(name, True)}
            for name in FIELDS
        },
        "sent_to_review": sum(d["review"] for d in documents),
        # The number that matters most: wrong data that nobody was asked to look at.
        "silent_errors": [d["name"] for d in documents if not d["correct"] and not d["review"]],
        "missed_bad_documents": [d["name"] for d in documents if d["must_review"] and not d["review"]],
        "needless_reviews": [d["name"] for d in documents if d["correct"] and d["review"] and not d["must_review"]],
        "median_seconds": {
            "pdf": round(median(d["seconds"] for d in documents if not d["photo"]), 2),
            "photo": round(median(d["seconds"] for d in documents if d["photo"]), 2),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-accuracy", type=float, default=0, help="fail below this percentage")
    parser.add_argument("--save", type=Path, help="write the summary as JSON")
    parser.add_argument("--details", action="store_true", help="show wrong values")
    options = parser.parse_args()

    expected = json.loads((HERE / "expected.json").read_text())
    with ThreadPoolExecutor(2) as pool:
        documents = list(pool.map(lambda pair: evaluate(*pair), expected.items()))
    summary = summarise(documents)

    print(f"Extractor: {summary['driver']}, documents: {summary['documents']}\n")
    print(f"{'Field':<20}{'All':>8}{'PDF':>8}{'Photo':>8}")
    for name, row in summary["fields"].items():
        print(f"{name:<20}{row['all']:>7}%{row['pdf']:>7}%{row['photo']:>7}%")
    print(f"\nAll values: {summary['accuracy']}%")
    for key in (
        "sent_to_review",
        "silent_errors",
        "missed_bad_documents",
        "needless_reviews",
        "median_seconds",
    ):
        print(f"{key}: {summary[key]}")
    if options.details:
        for document in documents:
            print(document["name"], "review" if document["review"] else "ready", document["wrong"] or "")
    if options.save:
        options.save.parent.mkdir(exist_ok=True)
        options.save.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")

    failed = summary["accuracy"] < options.min_accuracy or summary["silent_errors"] or summary["missed_bad_documents"]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
