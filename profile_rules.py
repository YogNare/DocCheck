from pdf_span import family
from results import State

PROFILE = "Профиль организации"


def check_running_text(book, audit, page, indices, *, title, origin, default_origin, required, tolerance):
    if required and not indices:
        audit.record("custom.margin", PROFILE, State.FAIL, page.number, f"{title} не обнаружен")
    if origin is None and not required:
        return
    expected = default_origin if origin is None else origin
    for index in indices:
        delta = book.lines[index].center_y - expected
        if abs(delta) > tolerance:
            side = "ниже" if delta > 0 else "выше"
            audit.record("custom.margin", PROFILE, State.FAIL, page.number,
                         f"{title} {side} ожидаемого на {abs(delta):.1f} пт", index)


def check_first_indent(line, audit, left, parameters):
    expected = parameters.first_line_indent
    if expected is None or line.paragraph.kind != "обычный" or line.paragraph.lines[0] is not line:
        return
    if left is None:
        state, message = State.REVIEW, "Левое поле неизвестно."
    else:
        actual = line.x0 - left
        state = State.PASS if abs(actual - expected) <= parameters.tolerance else State.FAIL
        message = f"Отступ {actual:.1f} пт, ожидается {expected} пт"
    audit.record("custom.indent", PROFILE, state, line.page.number, message, line.index)


def check_profile(book, audit, parameters):
    expected_font = family(parameters.body_font) if parameters.body_font else None
    for page in book.pages:
        check_running_text(
            book, audit, page, page.header, title="Верхний колонтитул",
            origin=parameters.header_origin, default_origin=0,
            required=parameters.require_header, tolerance=parameters.tolerance,
        )
        check_running_text(
            book, audit, page, page.footer, title="Нижний колонтитул",
            origin=parameters.footer_origin, default_origin=789,
            required=parameters.require_footer, tolerance=parameters.tolerance,
        )
        left = page.body_left if page.body_left is not None else book.body_left
        for index in page.body:
            line = book.lines[index]
            if line.role != "body":
                continue
            check_first_indent(line, audit, left, parameters)
            for pos, span in enumerate(line.spans):
                if parameters.body_size is not None and span.size < parameters.body_size - .05:
                    audit.record("custom.size", PROFILE, State.FAIL, page.number,
                                 f"Спан {pos}: размер {span.size:g}, минимум {parameters.body_size:g}", index)
                if expected_font is not None and family(span.font) != expected_font:
                    audit.record("custom.font", PROFILE, State.FAIL, page.number,
                                 f"Спан {pos}: шрифт {span.font}, ожидается {parameters.body_font}", index)
