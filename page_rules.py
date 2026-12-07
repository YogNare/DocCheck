from statistics import median

from layout import GEOMETRY_TOLERANCE as TOL, POINTS_PER_MM as MM
from pdf_span import family
from results import State, outcome

FONT_EPS = 0.05
BODY_CODES = ("text.size", "text.color", "text.family", "text.indent", "text.spacing",
              "margin.left", "margin.right", "margin.top", "margin.bottom")


def skipped_body(audit, page, state, reason):
    for code in BODY_CODES:
        audit.record(code, "6.1.1", state, page, reason)


def page_checks(book, page, audit, appendix):
    n = page.number
    width, height = sorted((page.width, page.height))

    def matches_format(width_mm, height_mm):
        return abs(width - width_mm * MM) < TOL and abs(height - height_mm * MM) < TOL

    if matches_format(297, 420):
        audit.record("page.format", "6.1.1", State.PASS if appendix else State.REVIEW, n,
                     "Формат A3. Применимость исключения определяется содержанием листа.")
    else:
        outcome(audit, "page.format", "6.1.1", n, matches_format(210, 297),
                f"Размер листа {width / MM:.1f} × {height / MM:.1f} мм.")
    if page.rotated:
        audit.record("page.rotation", "6.1", State.REVIEW, n, "Поворот страницы требует визуальной оценки полей и зон.")
    if not page.lines:
        audit.record("text.layer", "6.1", State.REVIEW, n, "Текстовый слой отсутствует. Текст, отступы, номер, заголовки и ссылки проверить невозможно.")
        skipped_body(audit, n, State.REVIEW, "Нет текстового слоя для измерения.")
        audit.record("page.number", "6.3", State.REVIEW, n, "Нет текстового слоя для проверки печатного номера.")
        return
    has_large_image = any(
        (right - left) * (bottom - top) > page.width * page.height * .55
        for left, top, right, bottom in page.images
    )
    sparse_image = has_large_image and sum(len(str(book.lines[i]).strip()) for i in page.body) < 80
    if page.images and (not page.body or sparse_image):
        audit.record("text.layer", "6.1", State.REVIEW, n, "На странице доминирует изображение, текстовый слой отсутствует или фрагментарен.")
    else:
        audit.record("text.layer", "6.1", State.PASS, n, f"Извлечено строк: {len(page.lines)}.")
    title = audit.scope == "full" and page.physical == 1
    check_page_number(book, page, audit, title=title, appendix=appendix, sparse_image=sparse_image)
    if title:
        audit.record("text.body", "6.1.1", State.NA, n, "Титульный лист имеет собственную схему оформления.")
        skipped_body(audit, n, State.NA, "Титульный лист проверяется по особым правилам.")
        return
    rows = [(i, book.lines[i]) for i in page.body if book.lines[i].role == "body"]
    if not rows:
        audit.record("text.body", "6.1.1", State.NA, n, "Область обычного текста не выделена.")
        skipped_body(audit, n, State.REVIEW if sparse_image else State.NA, "Обычный текст не выделен.")
        return
    check_typography_and_margins(page, rows, audit)
    check_indents(book, page, rows, audit)
    check_spacing(page, rows, audit)


def check_page_number(book, page, audit, *, title, appendix, sparse_image):
    number = page.number
    index = page.number_line
    if title:
        outcome(audit, "page.number.title", "6.3.2", number, index is None,
                "Титульный лист учитывается без печатного номера.", index)
        return
    if index is None:
        uncertain = appendix or page.rotated or sparse_image
        audit.record("page.number", "6.3.1", State.REVIEW if uncertain else State.FAIL, number,
                     "Нижний номер страницы не обнаружен.")
        return

    line = book.lines[index]
    printed = str(line).strip()
    if appendix and number != page.printed:
        audit.record("page.number", "6.3.1", State.REVIEW, number, f"Номер на листе приложения «{printed}» отличается от расчётного номера {number}.", index)
    else:
        outcome(audit, "page.number", "6.3.1", number, printed == str(number),
                f"Ожидается {number}, внизу страницы «{printed}».", index)
    offset = (line.x0 + line.x1 - page.width) / 2
    if abs(offset) <= TOL:
        state = State.PASS
    elif abs(offset - 7.5 * MM) <= TOL:
        state = State.REVIEW
    else:
        state = State.FAIL
    audit.record("page.number.center", "6.3.1", state, number,
                 f"Смещение от геометрического центра листа {offset:.1f} пт.", index)


def check_typography_and_margins(page, rows, audit):
    checks = (
        ("text.size", "кегль меньше 12 пт", State.FAIL, lambda span: span.size < 12 - FONT_EPS),
        ("text.color", "цвет шрифта отличается от чёрного", State.FAIL, lambda span: span.color != 0),
        ("text.family", "гарнитура отличается от рекомендуемой Times New Roman", State.ADVICE,
         lambda span: family(span.font) != "times new roman"),
    )
    for code, description, severity, violates in checks:
        affected = [index for index, line in rows
                    if any(violates(span) for span in line.spans if span.text.strip())]
        audit.record(
            code, "6.1.1", severity if affected else State.PASS, page.number,
            f"Проверено строк {len(rows)}. {description}: {len(affected)}.",
            affected[0] if affected else None, related=affected[1:],
        )

    margins = (
        ("left", 30, lambda line: line.visible_left),
        ("right", 15, lambda line: page.width - line.visible_right),
        ("top", 20, lambda line: line.y0),
        ("bottom", 20, lambda line: page.height - line.y1),
    )
    for name, limit_mm, distance in margins:
        index, nearest = min(rows, key=lambda row: distance(row[1]))
        observed = distance(nearest)
        limit = limit_mm * MM
        if observed < limit - TOL:
            state = State.FAIL
        elif abs(observed - limit) <= TOL:
            state = State.PASS
        else:
            state = State.REVIEW
        audit.record(
            "margin." + name, "6.1.1", state, page.number,
            f"До ближайшего видимого текста {observed / MM:.1f} мм. Требуемое поле {limit_mm} мм.",
            index, expected=f"{limit_mm} мм", actual=f"{observed / MM:.1f} мм",
        )


def check_indents(book, page, rows, audit):
    n = page.number
    left = page.body_left if page.body_left is not None else book.body_left
    starts = [(i, line) for i, line in rows if line.paragraph.kind == "обычный" and line.paragraph.lines[0] is line]
    if left is None or not starts:
        audit.record("text.indent", "6.1.1", State.REVIEW, n, "Недостаточно данных для проверки отступа первой строки.")
    else:
        for i, line in starts:
            indent = (line.x0 - left) / MM
            outcome(audit, "text.indent", "6.1.1", n, abs(indent - 12.5) <= TOL / MM, f"Отступ {indent:.1f} мм, ожидается 12,5 мм.", i, expected="12,5 мм", actual=f"{indent:.1f} мм")


def check_spacing(page, rows, audit):
    ratios = []
    for (index, line), (next_index, following) in zip(rows, rows[1:]):
        if next_index != index + 1 or line.paragraph is not following.paragraph:
            continue
        if not line.spans or not following.spans or following.center_y <= line.center_y:
            continue
        span, next_span = line.spans[0], following.spans[0]
        height = span.size * span.em_height
        if height > 0 and abs(span.size - next_span.size) < FONT_EPS:
            ratios.append((next_span.origin[1] - span.origin[1]) / height)

    state = State.REVIEW
    message = "Недостаточно сопоставимых строк для оценки интервала."
    if len(ratios) >= 2:
        ratio = median(ratios)
        if abs(ratio - 1.5) <= .12:
            state = State.PASS
        message = f"Оценка интервала по базовым линиям и метрикам шрифта {ratio:.2f}. Целевой интервал 1,5."
    audit.record("text.spacing", "6.1.1", state, page.number, message)


def check_pages(book, audit):
    appendix_pages = {h.page for h in book.headings if h.title.startswith("ПРИЛОЖЕНИЕ ")}
    first_appendix = min(appendix_pages, default=None)
    for page in book.pages:
        appendix = first_appendix is not None and page.number >= first_appendix
        page_checks(book, page, audit, appendix)
