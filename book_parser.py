from collections import Counter
import re
from statistics import median

from pdf_paragraph import PDFParagraph

MARKER = re.compile(r"^\s*(\d{1,3}[.)]|[а-яА-Яa-zA-Z][)]|[•▪–—-])\s+")
PAGE_NUMBER = re.compile(r"(?:стр\.?\s*)?(\d{1,8})\.?", re.I)
EDGE_FRACTION = .12
FIELD_BUCKET = 2


def edge_key(line):
    text = " ".join(str(line).casefold().split())
    return text, round(line.x0 / 4), round(line.center_y / 4)


def footer_position(page, line):
    return round((line.x0 + line.x1 - page.width) / 8), round((page.height - line.center_y) / 4)


def recover_numbers_below_images(book):
    positions = Counter(footer_position(page, book.lines[page.number_line])
                        for page in book.pages if page.number_line is not None)
    for page in book.pages:
        if page.number_line is not None or not page.body:
            continue
        index = page.body.stop - 1
        line = book.lines[index]
        if line.role != "graphic" or positions[footer_position(page, line)] < 2:
            continue
        number = PAGE_NUMBER.fullmatch(str(line).strip())
        if not number:
            continue
        center_x = (line.x0 + line.x1) / 2
        bottoms = [bottom for left, _, right, bottom in page.images if left <= center_x <= right]
        if bottoms and 0 <= line.y0 - max(bottoms) < 23:
            page.number_line = index
            page.printed = int(number[1])
            page.set_body(page.body.start, index)


def split_margins(book):
    counts = Counter()
    for page in book.pages:
        top = EDGE_FRACTION * page.height
        bottom = (1 - EDGE_FRACTION) * page.height
        page_lines = (book.lines[index] for index in page.lines)
        counts.update({edge_key(line) for line in page_lines
                       if line.role == "body" and (line.center_y < top or line.center_y > bottom)})
    for page in book.pages:
        start, stop = page.lines.start, page.lines.stop
        page.printed = page.number_line = None
        while stop > start:
            line = book.lines[stop - 1]
            text = str(line).strip()
            if line.role != "body" or line.center_y < (1 - EDGE_FRACTION) * page.height:
                break
            matched = PAGE_NUMBER.fullmatch(text)
            if matched and page.number_line is None:
                page.number_line = stop - 1
                page.printed = int(matched[1])
            elif matched or len(text) < 3 or counts[edge_key(line)] < 2:
                break
            stop -= 1
        while start < stop:
            line = book.lines[start]
            text = str(line).strip()
            if (line.role != "body" or line.center_y > EDGE_FRACTION * page.height
                    or len(text) < 3 or text.isupper() or counts[edge_key(line)] < 2):
                break
            start += 1
        page.set_body(start, stop)
    recover_numbers_below_images(book)


def left_position(lines):
    lines = list(lines)
    long_lines = []
    for line in lines:
        text = str(line)
        if len(text.strip()) >= 45 and not MARKER.match(text):
            long_lines.append(line)
    selected = long_lines if len(long_lines) >= 3 else lines
    counts = Counter(round(line.x0 / FIELD_BUCKET) * FIELD_BUCKET for line in selected)
    if not counts:
        return None
    ranked = counts.most_common(2)
    if len(ranked) == 2 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0] if ranked[0][1] >= 2 else None


def page_text_geometry(book, page):
    lines = [book.lines[index] for index in page.body if book.lines[index].role == "body"]
    page.body_left = left_position(lines)
    if page.body_left is not None and book.body_left is not None and page.body_left > book.body_left + 4:
        if any(abs(line.x0 - book.body_left) <= 3 for line in lines):
            page.body_left = book.body_left
    left = page.body_left if page.body_left is not None else book.body_left
    gaps = [
        line.center_y - prior.center_y
        for prior, line in zip(lines, lines[1:])
        if line.index == prior.index + 1 and line.center_y > prior.center_y + 2
    ]
    return left, median(gaps) if gaps else 0


def paragraph_break(line, previous, current, marker, left, pitch):
    if line.role != "body":
        return line.role
    if marker:
        return "маркер " + marker
    if previous is None or previous.role != "body":
        return "начало текста"

    same_page = previous.page is line.page
    ends_sentence = str(previous).rstrip().endswith((".", "!", "?"))
    if same_page and line.y0 < previous.y0 - 10 and line.x0 > previous.x0:
        return "начало колонки"
    if same_page and pitch and line.center_y - previous.center_y > 1.45 * pitch:
        return "увеличенный интервал"
    if left is not None and not current.marker and line.x0 > left + 3:
        if previous.x0 <= left + 3 or ends_sentence:
            return "отступ первой строки"
    if same_page and previous.block != line.block and ends_sentence:
        if current.marker or previous.x1 < line.page.width * .75:
            return "завершённый абзац и новый текстовый блок"
    return ""


class PDFBookParser:
    def __init__(self, book):
        self.book = book

    def paragraph_split(self, *, margins_ready=False):
        book = self.book
        for line in book.lines:
            line.paragraph = None
        if not margins_ready:
            split_margins(book)
        prose = (book.lines[i] for page in book.pages for i in page.body if book.lines[i].role == "body")
        book.body_left = left_position(prose)
        book.paragraphs = []

        previous = current = None
        for page in book.pages:
            left, pitch = page_text_geometry(book, page)
            if not page.body:
                previous = current = None
            for index in page.body:
                line = book.lines[index]
                match = MARKER.match(str(line).replace("\u200b", " ")) if line.role == "body" else None
                marker = match[1] if match else ""
                reason = paragraph_break(line, previous, current, marker, left, pitch)
                if reason:
                    kind = "пункт списка" if marker else "обычный"
                    current = PDFParagraph(
                        number=len(book.paragraphs) + 1, kind=kind if line.role == "body" else line.role,
                        reason=reason, marker=marker,
                    )
                    book.paragraphs.append(current)
                current.add_line(line)
                previous = line
        return book.paragraphs
