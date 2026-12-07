from base64 import b64encode
from difflib import SequenceMatcher

from layout import bounds
from report_labels import ACTIONS, GROUPS, LABELS, category_for


def percent_box(page, box):
    if box is None:
        return None
    x0, y0, x1, y1 = box
    left, right = x0 / page.width, x1 / page.width
    top, bottom = y0 / page.height, y1 / page.height
    match page.rotation:
        case 0:
            edges = left, top, right, bottom
        case 90:
            edges = 1 - bottom, left, 1 - top, right
        case 180:
            edges = 1 - right, 1 - bottom, 1 - left, 1 - top
        case 270:
            edges = top, 1 - right, bottom, 1 - left
        case _:
            raise KeyError(page.rotation)
    return [round(100 * max(0, min(1, edge)), 3) for edge in edges]


def source_lines(book):
    lines = [
        {"p": line.page.number, "text": str(line).strip(), "box": percent_box(line.page, bounds(line))}
        for line in book.lines
    ]
    ranges = [(heading.line, heading.end) for heading in book.headings]
    ranges.extend((entry.source_line, entry.end_line) for entry in book.contents or ())
    for first, last in ranges:
        if first is None or last is None or first == last:
            continue
        page = book.lines[first].page
        boxes = (bounds(line) for line in book.lines[first:last + 1] if line.page is page)
        left, top, right, bottom = zip(*boxes)
        group = (min(left), min(top), max(right), max(bottom))
        lines[first]["groupBox"] = percent_box(page, group)
    return lines


def changed_words(expected, actual):
    left_changes, right_changes = [], []
    matcher = SequenceMatcher(None, expected.split(), actual.split(), autojunk=False)
    for operation, left_start, left_end, right_start, right_end in matcher.get_opcodes():
        if operation != "equal":
            left_changes.extend(range(left_start, left_end))
            right_changes.extend(range(right_start, right_end))
    return [left_changes, right_changes]


def finding_card(result, page, lines, *, include_actions=True):
    group = result.code.partition(".")[0]
    card = {
        "status": result.state.name,
        "page": result.page,
        "title": result.title or LABELS.get(result.code) or GROUPS.get(group, "Оформление"),
        "code": result.code,
        "category": category_for(result.code),
        "clause": result.clause,
        "message": result.message,
        "line": result.line,
        "related": result.related,
        "box": percent_box(page, result.box),
        "expected": result.expected,
        "actual": result.actual,
    }
    if include_actions:
        fallback = "Сверьте наблюдение с указанным основанием проверки."
        card["action"] = result.action or ACTIONS.get(result.code) or ACTIONS.get(group, fallback)
    if result.code == "toc.match" and result.expected and result.actual and result.line is not None:
        card["box"] = lines[result.line].get("groupBox", card["box"])
        if result.related and result.expected != result.actual:
            card["changed"] = changed_words(result.expected, result.actual)
    return card


def payload(book, records, *, include_actions=True):
    by_number = {page.number: page for page in book.pages}
    pages = {
        page.number: {
            "physical": page.physical,
            "printed": page.printed,
            "image": b64encode(image).decode("ascii"),
        }
        for page, image in zip(book.pages, book.previews(), strict=True)
    }
    lines = source_lines(book)
    items = [
        finding_card(result, by_number[result.page], lines, include_actions=include_actions)
        for result in records
    ]
    return {"pages": pages, "lines": lines, "items": items}
