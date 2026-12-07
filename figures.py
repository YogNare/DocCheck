from collections import defaultdict
from dataclasses import dataclass, field
import re

from layout import CAPTION_GAP, Box

NUMBER = r"(?:[А-ЯЁA-Z]\.)?\d+(?:\.\d+)*"
CAPTION = re.compile(rf"^(Рисунок|Рис\.)\s*({NUMBER})(?!\d)\s*(.*)$", re.I)
REFERENCE = re.compile(rf"\b(?:рисунк(?:е|ом|а|у|и|ах|ов|ам|ами)|рисунок|рис\.)\s*"
                       rf"({NUMBER}(?:\s*(?:[,–—-]|\bи\b)\s*{NUMBER})*)", re.I)


@dataclass
class Figure:
    page: int
    number: str
    line: int
    caption: str
    references: list[tuple[int, int]] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    box: Box | None = None


def mentions(text, known):
    for match in REFERENCE.finditer(text):
        parts = re.split(r"\s*([,–—-]|\bи\b)\s*", match[1], flags=re.I)
        yield parts[0].upper()
        for pos in range(2, len(parts), 2):
            lo, sep, hi = parts[pos - 2:pos + 1]
            left, _, first = lo.upper().rpartition(".")
            right, _, last = hi.upper().rpartition(".")
            if sep in "-–—" and left == right and first.isdecimal() and last.isdecimal():
                prefix = left + "." if left else ""
                if 0 < int(last)-int(first) <= 1000:
                    yield from (prefix + str(k) for k in range(int(first)+1, int(last)))
                else:
                    for number in known:
                        group, _, suffix = number.rpartition(".")
                        if group == left and suffix.isdecimal() and int(first) < int(suffix) < int(last):
                            yield number
            yield hi.upper()


def match_image(figure, caption_lines, boxes, taken, last_caption_y):
    line = caption_lines[0]
    nearby = []
    for index, box in enumerate(boxes):
        left, top, right, bottom = box
        overlaps_caption = min(line.x1, right) > max(line.x0, left)
        above_caption = last_caption_y < top < line.y1 and bottom >= line.y0 - CAPTION_GAP
        if index not in taken and overlaps_caption and above_caption:
            nearby.append(box)
            taken.add(index)
    if not nearby:
        figure.review.append("Не удалось установить границы иллюстрации над подписью.")
        return

    lefts, tops, rights, bottoms = zip(*nearby)
    left, right = min(lefts), max(rights)
    figure.box = (left, min(tops), right, max(bottoms))
    caption_left = min(row.x0 for row in caption_lines)
    caption_right = max(row.x1 for row in caption_lines)
    delta = (caption_left + caption_right - left - right) / 2
    if figure.box[3] > line.y0 + 2:
        figure.review.append("Распознанная область изображения пересекается с подписью.")
    elif abs(delta) > 6:
        figure.review.append(f"Центры подписи и изображения расходятся на {abs(delta):.1f} пт.")


def read_caption(book, page, figure, label, tail, excluded):
    i = figure.line
    line = book.lines[i]
    if label != "Рисунок":
        figure.issues.append("6.5.7 · Обозначение должно начинаться со слова «Рисунок».")
    if tail and not re.match(r"^[—–]\s*\S", tail):
        figure.issues.append("6.5.7 · Между номером и названием требуется тире.")
    title = tail.lstrip(".:–—- ").strip()
    if title[:1].islower():
        figure.issues.append("6.5.8 · Название начинается со строчной буквы.")
    caption_lines = [line]
    last = line
    for j in range(i + 1, page.body.stop):
        nxt = book.lines[j]
        if (nxt.role != "body" or nxt.y0 - last.y1 > last.spans[0].size or nxt.y0 <= last.y0
                or abs(nxt.spans[0].size - line.spans[0].size) > .2
                or abs((nxt.x0 + nxt.x1 - line.x0 - line.x1) / 2) > 24
                or CAPTION.match(str(nxt).strip())):
            break
        excluded.add(j)
        nxt.role = "caption"
        figure.caption += " " + str(nxt).strip()
        caption_lines.append(nxt)
        last = nxt
    if last is not line:
        figure.review.append("6.5.8 · У многострочной подписи не подтверждены одинарный интервал и отсутствие переносов.")
    if figure.caption.endswith("."):
        figure.issues.append("6.5.7–6.5.8 · В конце подписи стоит точка.")
    return caption_lines


def inspect_figures(book):
    figures, unmatched = [], []
    excluded = set()
    groups = defaultdict(int)
    book.dangling_figures = []
    book.abbreviated_references = []
    for page in book.pages:
        boxes = list(page.images) + list(getattr(page, "vectors", ()))
        taken = set()
        last_caption_y = -1
        for i in page.body:
            line = book.lines[i]
            if line.role in ("toc", "heading", "table", "toc_heading"):
                continue
            match = CAPTION.match(str(line).strip())
            if not match:
                continue
            label, number, tail = match.groups()
            if re.match(r"^(?:содержит|показывает|представляет|иллюстрирует|привед[её]н|представлен)\b", tail, re.I):
                continue
            if tail[:1].islower() and not any(
                    max(line.x0, b[0]) < min(line.x1, b[2]) and 0 <= line.y0 - b[3] < CAPTION_GAP for b in boxes):
                continue
            figure = Figure(page.number, number.upper(), i, str(line).strip())
            figures.append(figure)
            excluded.add(i)
            line.role = "caption"
            caption_lines = read_caption(book, page, figure, label, tail, excluded)
            group, _, seq = figure.number.rpartition(".")
            expected = groups[group] + 1
            groups[group] = int(seq)
            if int(seq) != expected:
                figure.issues.append(f"6.5.4–6.5.6 · По порядку ожидается номер {expected} в этой серии.")
            match_image(figure, caption_lines, boxes, taken, last_caption_y)
            last_caption_y = line.y1
        for k, box in enumerate(boxes):
            if k not in taken:
                unmatched.append((page.number, box))
    attach_references(book, figures, excluded)
    return figures, unmatched


def reference_text(book, page_index, index, excluded):
    page = book.pages[page_index]
    text = str(book.lines[index]).strip()
    if not re.search(r"(?:рисунк\w*|рисунок|рис\.|[,–—-]|\bи)\s*$", text, re.I):
        return text
    following = index + 1
    if following not in page.body:
        if page_index + 1 >= len(book.pages):
            return text
        next_body = book.pages[page_index + 1].body
        if not next_body:
            return text
        following = next_body.start
    line = book.lines[following]
    if following in excluded or line.role != "body":
        return text
    number = re.match(rf"^\s*({NUMBER}(?:\s*(?:[,–—-]|\bи\b)\s*{NUMBER})*)", str(line), re.I)
    return text + " " + number[1] if number else text


def attach_references(book, figures, excluded):
    by_number = defaultdict(list)
    for figure in figures:
        by_number[figure.number].append(figure)

    for page_index, page in enumerate(book.pages):
        for index in page.body:
            if index in excluded or book.lines[index].role != "body":
                continue
            text = reference_text(book, page_index, index, excluded)
            if re.search(r"\bрис\.\s*" + NUMBER, text, re.I):
                book.abbreviated_references.append((page.number, index))
            for number in sorted(set(mentions(text, by_number))):
                if number not in by_number:
                    book.dangling_figures.append((page.number, index, number))
                    continue
                for figure in by_number[number]:
                    figure.references.append((page.number, index))

    for figure in figures:
        if not figure.references:
            figure.review.append("6.5.1 · Ссылка не найдена в распознанном тексте.")
            continue

        page, index = figure.references[0]
        below_image = page == figure.page and figure.box and book.lines[index].y0 > figure.box[3]
        if figure.page - page not in (0, 1) or index > figure.line or below_image:
            location = "после рисунка" if index > figure.line or page == figure.page else "более чем за страницу до рисунка"
            figure.issues.append(f"6.5.1 · Первая распознанная ссылка находится {location} (стр. {page}).")
