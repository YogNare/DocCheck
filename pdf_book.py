from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re
from typing import TYPE_CHECKING

import pymupdf

from book_parser import PDFBookParser, split_margins
from contents_check import inspect_contents
from figures import inspect_figures
from layout import graphics, reading_order, text_grids
from pdf_line import PDFLine
from pdf_page import PDFPage
from tables import inspect_tables

if TYPE_CHECKING:
    from contents_check import Entry, Heading
    from figures import Figure
    from pdf_paragraph import PDFParagraph
    from results import Audit
    from tables import Table


def inside(line, box, pad=0):
    x, y = (line.x0 + line.x1) / 2, line.center_y
    return box[0] - pad <= x <= box[2] + pad and box[1] <= y <= box[3]


def belongs_to_same_text_line(previous, fragment):
    if previous is None or previous.role != "body" or fragment.role != "body":
        return False
    if previous.direction != (1, 0) or fragment.direction != (1, 0):
        return False
    baseline_gap = abs(previous.spans[-1].origin[1] - fragment.spans[0].origin[1])
    gap = fragment.x0 - previous.x1
    separated_by_space = str(previous)[-1].isspace() or str(fragment)[0].isspace()
    return baseline_gap < .6 and -.5 <= gap <= max(18, fragment.spans[0].size * 1.6) and separated_by_space


def assemble_block(lines):
    baselines = defaultdict(list)
    for line in lines:
        baseline = round(line.spans[0].origin[1])
        baselines[baseline].append(line)

    rows_with_cells = [row for row in baselines.values() if len(row) >= 2]
    column_counts = Counter()
    for row in rows_with_cells:
        column_counts.update({round(cell.x0 / 3) for cell in row})
    columns = {x for x, count in column_counts.items() if count >= 2}
    if len(columns) >= 2:
        for row in rows_with_cells:
            if sum(round(cell.x0 / 3) in columns for cell in row) < 2:
                continue
            for cell in row:
                if cell.role == "body":
                    cell.role = "table"

    merged = []
    for row in baselines.values():
        for fragment in sorted(row, key=lambda line: line.x0):
            previous = merged[-1] if merged else None
            if not belongs_to_same_text_line(previous, fragment):
                merged.append(fragment)
                continue
            previous.spans.extend(fragment.spans)
            previous.x1 = max(previous.x1, fragment.x1)
            previous.visible_right = max(previous.visible_right, fragment.visible_right)
            previous.y0 = min(previous.y0, fragment.y0)
            previous.y1 = max(previous.y1, fragment.y1)
    return merged


def classify_line(line, text, tables, images):
    if any(inside(line, box) for box, _ in tables):
        return "table"
    if line.direction != (1, 0):
        return "graphic"
    if len(text) <= 35 and any(inside(line, box, 16 if len(text) <= 3 else 0) for box in images):
        return "graphic"
    if len(text) <= 2 and any(x0 - 4 <= line.x0 <= x1 + 4 and 0 <= line.y0 - y1 < 23
                              for x0, _, x1, y1 in images):
        return "graphic"
    if images and re.fullmatch(r"[а-я](?:\s+[а-я])+", text):
        return "graphic"
    return "body"


def extract_lines(page, tables, boxes):
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    page_lines = []
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        block_lines = []
        for raw in block.get("lines", ()):
            line = PDFLine(block=block["number"], direction=tuple(raw["dir"]))
            for span in raw["spans"]:
                chars = span["chars"]
                visible = [c["bbox"] for c in chars if c["c"].strip()]
                span["text"] = "".join(c["c"] for c in chars)
                if visible:
                    span["visible_x"] = (min(box[0] for box in visible), max(box[2] for box in visible))
                line.add_span(span)
            text = str(line).replace("\u200b", "").strip()
            if not text:
                continue
            line.role = classify_line(line, text, tables, boxes)
            block_lines.append(line)
        page_lines.extend(assemble_block(block_lines))
    return page_lines


def selected_pdf(source: Path, start_sheet: int) -> bytes:
    with pymupdf.open(source) as original:
        if original.needs_pass:
            raise ValueError("Для чтения PDF требуется пароль")
        if start_sheet > original.page_count:
            raise ValueError(f"В PDF {original.page_count} листов, начальный лист {start_sheet} вне диапазона")
        with pymupdf.open() as selected:
            # Ссылки могут вести на исключённые листы. Для анализа нужны текст и геометрия.
            selected.insert_pdf(original, from_page=start_sheet - 1, to_page=original.page_count - 1,
                                links=False)
            return selected.tobytes(garbage=3)


class PDFBook:
    headings: list[Heading]
    toc_pages: set[int]
    missing_from_contents: list[Heading]
    contents: list[Entry] | None
    figures: list[Figure]
    unmatched_images: list
    dangling_figures: list
    abbreviated_references: list
    table_objects: list[Table]
    unbound_table_labels: list
    paragraphs: list[PDFParagraph]
    body_left: float | None
    last_audit: Audit | None

    def __init__(self, path, first_page=4, *, start_sheet=1):
        self._load(path, first_page, start_sheet)
        self.analyze_layout()

    @classmethod
    def read(cls, path, first_page=4, *, start_sheet=1):
        book = cls.__new__(cls)
        book._load(path, first_page, start_sheet)
        return book

    def _load(self, path, first_page, start_sheet):
        if type(first_page) is not int or first_page < 1:
            raise ValueError("Номер первой страницы должен быть положительным целым")
        if type(start_sheet) is not int or start_sheet < 1:
            raise ValueError("Начальный лист PDF должен быть положительным целым")
        source = Path(path)
        self.name = source.name
        if start_sheet == 1:
            self.source_bytes = source.read_bytes()
        else:
            self.source_bytes = selected_pdf(source, start_sheet)
        self.pages, self.lines = [], []
        with pymupdf.open(stream=self.source_bytes, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("Для чтения PDF требуется пароль")
            self.total_sheets = start_sheet - 1 + len(doc)
            for physical, page in enumerate(doc, start_sheet):
                self._read_page(page, physical, first_page + physical - 1)
        if not self.pages:
            raise ValueError("PDF не содержит страниц")
        self.lines = tuple(self.lines)
        for page in self.pages:
            page.all_lines = self.lines
        self.last_audit = None

    def _read_page(self, page, physical, expected):
        start = len(self.lines)
        boxes = [tuple(info["bbox"]) for info in page.get_image_info()]
        tables, vectors = graphics(page)
        page_lines = extract_lines(page, tables, boxes)
        tables += list(text_grids(page_lines, tables))
        table_regions = [pymupdf.Rect(box) for box, _ in tables]
        figure_regions = []
        for box in vectors:
            region = pymupdf.Rect(box)
            threshold = 0.75 * region.get_area()
            if not any((region & table).get_area() >= threshold for table in table_regions):
                figure_regions.append(box)
        self.lines.extend(reading_order(page_lines, page.cropbox.width))
        self.pages.append(PDFPage(expected, page.cropbox.width, page.cropbox.height, self.lines,
                                  range(start, len(self.lines)), images=boxes, physical=physical,
                                  tables=tables, vectors=figure_regions, rotated=bool(page.rotation),
                                  rotation=page.rotation))

    def iter_body_lines(self):
        for page in self.pages:
            for index in page.body:
                line = self.lines[index]
                if line.role == "body":
                    yield line

    def previews(self):
        with pymupdf.open(stream=self.source_bytes, filetype="pdf") as doc:
            for page in doc:
                scale = min(1.55, 1200 / max(page.rect.width, page.rect.height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                yield pixmap.tobytes("jpeg", jpg_quality=76)

    def analyze_layout(self):
        for line in self.lines:
            if line.role not in ("graphic", "table"):
                line.role = "body"
        self.last_audit = None
        split_margins(self)
        self.contents = inspect_contents(self)
        self.figures, self.unmatched_images = inspect_figures(self)
        self.table_objects = inspect_tables(self)
        PDFBookParser(self).paragraph_split(margins_ready=True)

    @property
    def standard_space(self):
        return self.body_left

    def __str__(self):
        return "\n".join(map(str, self.pages))
