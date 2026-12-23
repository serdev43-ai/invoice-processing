"""One representation of a document, whether the text came from a PDF or from OCR."""

import re
from dataclasses import dataclass, field
from functools import cached_property


@dataclass(frozen=True)
class Word:
    text: str
    # Position on the page, each value from 0 to 1.
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = 1.0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


@dataclass(frozen=True)
class Segment:
    """Words that stand close together: a sentence, a label or a table cell."""

    words: tuple[Word, ...]

    @cached_property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    @property
    def x0(self) -> float:
        return self.words[0].x0

    @property
    def x1(self) -> float:
        return self.words[-1].x1


@dataclass(frozen=True)
class Row:
    page: int
    segments: tuple[Segment, ...]

    @cached_property
    def text(self) -> str:
        return " ".join(segment.text for segment in self.segments)

    @property
    def words(self) -> list[Word]:
        return [word for segment in self.segments for word in segment.words]


@dataclass
class DocumentText:
    rows: list[Row] = field(default_factory=list)
    used_ocr: bool = False

    @cached_property
    def text(self) -> str:
        """Plain text for the model. Wide gaps become ' | ', so table columns stay apart."""
        lines, page = [], 0
        for row in self.rows:
            if row.page != page:
                page = row.page
                lines.append(f"--- page {page} ---")
            lines.append(" | ".join(segment.text for segment in row.segments))
        return "\n".join(lines)


def build_rows(words: list[Word], page: int, aspect: float) -> list[Row]:
    """Groups words into rows by height and splits rows at wide gaps. Aspect is page height / width."""
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.y0 + w.y1) / 2):
        middle = (word.y0 + word.y1) / 2
        if rows:
            last = rows[-1]
            row_middle = sum((w.y0 + w.y1) / 2 for w in last) / len(last)
            row_height = sum(w.height for w in last) / len(last)
            if abs(middle - row_middle) < 0.5 * row_height:
                last.append(word)
                continue
        rows.append([word])

    result = []
    for row in rows:
        row.sort(key=lambda w: w.x0)
        gap = 1.1 * aspect * sorted(w.height for w in row)[len(row) // 2]
        segments, current = [], [row[0]]
        for word in row[1:]:
            if word.x0 - current[-1].x1 > gap:
                segments.append(Segment(tuple(current)))
                current = []
            current.append(word)
        segments.append(Segment(tuple(current)))
        result.append(Row(page, tuple(segments)))
    return result


# OCR cannot tell these Cyrillic and Latin letters apart, and neither can a person.
LOOKALIKES = str.maketrans("авеіјкмнорстухь", "abeijkmhopctyxb")


def squash(text: str) -> str:
    """Letters and digits only, for comparison: spaces, dashes and quotes differ too often."""
    return re.sub(r"[\W_]+", "", text.lower()).translate(LOOKALIKES)
