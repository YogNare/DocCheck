import re

from contents_check import STRUCTURAL, bold, key
from layout import GEOMETRY_TOLERANCE as TOL, POINTS_PER_MM as MM
from results import State, outcome


def check_structure(book, a):
    first = book.pages[0].number
    names = {key(heading.title) for heading in book.headings}
    if a.scope == "fragment":
        a.record("structure.elements", "4–5", State.NA, first, "Вход — фрагмент. Состав полного отчёта неизвестен.")
    else:
        missing = State.REVIEW if a.incomplete_text else State.FAIL
        for name in ("реферат", "введение", "заключение"):
            found = name in names
            status = "найден." if found else "не распознан."
            a.record("structure.elements", "4–5", State.PASS if found else missing, first,
                     f"Структурный элемент «{name}» {status}")
        if "список исполнителей" not in names:
            a.record("structure.authors", "5.2", State.REVIEW, first, "Список исполнителей не распознан. Сведения об исполнителе могут быть на титульном листе.")
    section_numbers = {}
    for heading in book.headings:
        page = book.lines[heading.line].page
        line = book.lines[heading.line]
        structural = key(heading.title) in STRUCTURAL or heading.title.startswith("ПРИЛОЖЕНИЕ ")
        if heading.number:
            parts = heading.number.split(".")
            parent = tuple(parts[:-1])
            idx = int(parts[-1])
            prior = section_numbers.get(parent)
            if prior is not None or a.scope == "full":
                expected = (prior or 0) + 1
                outcome(a, "heading.sequence", "6.4.1", heading.page, idx == expected,
                        f"Номер {heading.number}, ожидаемый номер на этом уровне {expected}.", heading.line)
            section_numbers[parent] = idx
        if structural or (heading.number and "." not in heading.number):
            good = heading.line == page.body.start and not any(box[3] < line.y0 for box in page.images)
            message = "начинается с новой страницы" if good else "начинается не с новой страницы"
            outcome(a, "heading.new_page", "6.2.1", heading.page, good, f"Раздел «{heading.title}» {message}.", heading.line)
        if not (structural or heading.number):
            continue
        outcome(a, "heading.end", "6.2", heading.page, not heading.title.endswith("."), "Конечная точка заголовка: " + heading.title, heading.line)
        for index in range(heading.line, heading.end + 1):
            part = book.lines[index]
            if not structural and any(span.char_flags & 2 for span in part.spans):
                a.record("heading.underline", "6.2.3", State.FAIL, heading.page,
                         "В заголовке распознано подчёркивание.", index)
            if index < heading.end and str(part).rstrip().endswith(("-", "‐", "\u00ad")):
                a.record("heading.hyphen", "6.2.4", State.REVIEW, heading.page,
                         "Строка заголовка заканчивается дефисом. Возможен перенос слова.", index, related=(index + 1,))
        if structural:
            center = (line.x0 + line.x1) / 2
            area = (page.width + 15 * MM) / 2
            outcome(a, "heading.center", "6.2.1", heading.page, min(abs(center - page.width / 2), abs(center - area)) <= TOL,
                    "Центрирование заголовка структурного элемента.", heading.line)
            outcome(a, "heading.case", "6.2.1", heading.page, heading.title.isupper(), "Регистр заголовка: " + heading.title, heading.line)
        else:
            left = page.body_left if page.body_left is not None else book.body_left
            if left is None:
                a.record("heading.indent", "6.2.3", State.REVIEW, heading.page, "Не удалось определить базовое поле заголовка.", heading.line)
            else:
                outcome(a, "heading.indent", "6.2.3", heading.page, abs(line.x0 - left - 12.5 * MM) <= TOL,
                        f"Отступ заголовка от левого поля {(line.x0 - left) / MM:.1f} мм, ожидается 12,5 мм.", heading.line)
            all_bold = all(bold(book.lines[j]) for j in range(heading.line, heading.end + 1))
            message = "Полужирное начертание распознано" if all_bold else "Есть строки без полужирного начертания"
            outcome(a, "heading.bold", "6.2.3", heading.page, all_bold, f"{message} в заголовке «{heading.title}».", heading.line)


def check_contents(book, a):
    n = book.pages[0].number
    if book.contents is None:
        if len(book.pages) <= 10 and a.scope == "full":
            state = State.NA
        elif a.scope == "fragment" or a.incomplete_text:
            state = State.REVIEW
        else:
            state = State.FAIL
        a.record("toc.present", "5.4", state, n, "Содержание не найдено. Учитываются объём и границы входного документа.")
        return
    if not book.contents:
        a.record("toc.read", "5.4", State.REVIEW, min(book.toc_pages), "Заголовок содержания найден, пункты не извлечены.")
    for entry in book.contents:
        state = State.PASS if entry.status == "Совпадает" else State.FAIL
        if entry.status == "Несколько возможных заголовков":
            state = State.REVIEW
        if entry.line is None and (a.scope == "fragment" or a.incomplete_text):
            state = State.REVIEW
        if entry.line is not None and entry.printed is None and (state == State.PASS or entry.status == "Другая страница"):
            state = State.REVIEW
            message = "Печатный номер не прочитан. Сопоставление со страницей основано на расчётном номере."
        else:
            message = entry.status
        a.record("toc.match", "5.4.1", state, entry.source_page, f"{entry.title} — {message}", entry.source_line,
                 related=(entry.line,) if entry.line is not None else (), expected=f"{entry.title} · стр. {entry.expected or '—'}",
                 actual=f"{entry.heading} · стр. {entry.actual}" if entry.line is not None else entry.status)
        outcome(a, "toc.leader", "6.13", entry.source_page, entry.leader, "Отточие в записи: " + entry.title, entry.source_line)
    for heading in book.missing_from_contents:
        a.record("toc.missing_entry", "5.4.1", State.FAIL, heading.page, f"В содержании отсутствует «{heading.title}».", heading.line)


LIST_LETTERS = "абвгдежиклмнпрстуфхцшщэюя"


def check_lists(book, audit):
    levels = []
    for para in book.paragraphs:
        if para.kind != "пункт списка":
            levels.clear()
            continue
        line = para.lines[0]
        marker = para.marker
        token = marker.removesuffix(")")
        valid = marker in {"–", "—", "-"} or (
            marker.endswith(")") and (token.isdecimal() or token in LIST_LETTERS))
        outcome(audit, "list.marker", "6.4.6", line.page.number, valid,
                f"Маркер перечисления «{marker}».", line.index)
        while levels and line.x0 < levels[-1][0] - TOL:
            levels.pop()
        if levels and abs(levels[-1][0] - line.x0) <= TOL:
            _, old_token, previous = levels.pop()
            if old_token in LIST_LETTERS and token in LIST_LETTERS:
                follows = LIST_LETTERS.index(token) == LIST_LETTERS.index(old_token) + 1
            elif old_token.isdecimal() and token.isdecimal():
                follows = int(token) == int(old_token) + 1
            else:
                follows = True
            if not follows:
                audit.record("list.sequence", "6.4.6", State.REVIEW, line.page.number,
                             f"После «{previous.marker}» следует «{marker}». Граница перечислений не установлена.",
                             line.index, related=(previous.lines[0].index,))
            ending = str(previous.lines[-1]).rstrip()
            if ending and ending[-1] not in ",;.":
                audit.record("list.punctuation", "6.4.6", State.REVIEW, previous.lines[-1].page.number,
                             "Между соседними элементами списка не распознана запятая или точка с запятой.",
                             previous.lines[-1].index, related=(line.index,))
        levels.append((line.x0, token, para))
