from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pdf_span import PDFSpan

if TYPE_CHECKING:
    from pdf_page import PDFPage
    from pdf_paragraph import PDFParagraph


@dataclass(eq=False)
class PDFLine:
    x0: float = 0
    y0: float = 0
    x1: float = 0
    y1: float = 0
    spans: list[PDFSpan] = field(default_factory=list)
    page: "PDFPage | None" = field(default=None, repr=False)
    paragraph: "PDFParagraph | None" = field(default=None, repr=False)
    index: int = -1
    block: int = -1
    visible_left: float | None = None
    visible_right: float | None = None
    direction: tuple = (1, 0)
    role: str = "body"

    def add_span(self, raw_span):
        text = raw_span["text"].replace("\n", "")
        if not text:
            return
        x0, y0, x1, y1 = raw_span["bbox"]
        ink0, ink1 = raw_span.get("visible_x", (x0, x1))
        if text.strip():
            self.visible_left = ink0 if self.visible_left is None else min(self.visible_left, ink0)
            self.visible_right = ink1 if self.visible_right is None else max(self.visible_right, ink1)
        if self.spans:
            self.x0, self.y0 = min(self.x0, x0), min(self.y0, y0)
            self.x1, self.y1 = max(self.x1, x1), max(self.y1, y1)
        else:
            self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.spans.append(PDFSpan(
            text=text, font=raw_span["font"], size=raw_span["size"],
            x0=x0, y0=y0, x1=x1, y1=y1, origin=tuple(raw_span["origin"]),
            color=raw_span.get("color", 0), flags=raw_span.get("flags", 0),
            em_height=raw_span.get("ascender", 1) - raw_span.get("descender", -.15),
            char_flags=raw_span.get("char_flags", 0),
        ))

    @property
    def center_y(self):
        return (self.y0 + self.y1) / 2

    @property
    def origin(self):
        return self.center_y

    def __str__(self):
        return "".join(span.text for span in self.spans)
