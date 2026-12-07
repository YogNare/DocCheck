from dataclasses import dataclass, field
from pdf_line import PDFLine


@dataclass(eq=False)
class PDFParagraph:
    number: int
    lines: list[PDFLine] = field(default_factory=list, repr=False)
    kind: str = "обычный"
    reason: str = ""
    marker: str = ""

    def add_line(self, new_line):
        new_line.paragraph = self
        self.lines.append(new_line)

    def get_number(self):
        return self.number

    def get_lines(self):
        return self.lines
