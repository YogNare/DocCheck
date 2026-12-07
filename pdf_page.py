from collections.abc import Sequence
from dataclasses import dataclass, field
from pdf_line import PDFLine
from layout import Box


@dataclass(eq=False)
class PDFPage:
    number: int
    width: float
    height: float
    all_lines: Sequence[PDFLine] = field(repr=False)
    lines: range
    header: range = field(init=False)
    body: range = field(init=False)
    footer: range = field(init=False)

    images: list[Box] = field(default_factory=list, repr=False)

    physical: int = 1
    printed: int | None = None
    number_line: int | None = None
    tables: list[tuple[Box, int]] = field(default_factory=list)
    body_left: float | None = None
    rotated: bool = False

    rotation: int = 0
    vectors: list[Box] = field(default_factory=list, repr=False)

    def __post_init__(self):
        self.set_body(self.lines.start, self.lines.stop)
        for i in self.lines:
            self.all_lines[i].page = self
            self.all_lines[i].index = i

    def set_body(self, start, stop):
        self.header = range(self.lines.start, start)
        self.body = range(start, stop)
        self.footer = range(stop, self.lines.stop)

    def __str__(self):
        parts = [f"=== Страница {self.number} ==="]
        for label in ("header", "body", "footer"):
            parts.append(f"[{label}]")
            parts.extend(str(self.all_lines[i]) for i in getattr(self, label))
        return "\n".join(parts)
