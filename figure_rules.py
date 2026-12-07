from results import State, outcome


def check_figure_rules(book, a):
    groups_seen = set()
    modes = set()
    seen = set()
    sections = [
        heading for heading in book.headings
        if (heading.number and "." not in heading.number) or heading.title.startswith("ПРИЛОЖЕНИЕ ")
    ]
    for figure in book.figures:
        group = figure.number.rpartition(".")[0]
        current = next((section for section in reversed(sections) if section.line <= figure.line), None)
        if figure.number in seen:
            a.record("figure.duplicate", "6.5.4–6.5.6", State.FAIL, figure.page, f"Повтор номера {figure.number}.", figure.line)
        seen.add(figure.number)
        if current and current.title.startswith("ПРИЛОЖЕНИЕ "):
            label = current.title.split()[1]
            outcome(a, "figure.appendix", "6.5.5", figure.page, group == label, f"Префикс {group}, приложение {label}.", figure.line)
        elif not group or group[0].isdigit():
            modes.add("section" if group else "continuous")
            if group and current:
                outcome(a, "figure.section", "6.5.6", figure.page, group == current.number,
                        f"Рисунок {figure.number} в разделе {current.number}.", figure.line)
        for message in figure.issues:
            clause, _, text = message.partition(" · ")
            state = State.FAIL
            if clause == "6.5.4–6.5.6" and a.scope == "fragment" and group not in groups_seen:
                state = State.REVIEW
            a.record("figure." + clause, clause, state, figure.page, f"Рисунок {figure.number}. {text}", figure.line,
                     related=(figure.references[0][1],) if figure.references else ())
        groups_seen.add(group)
        for message in figure.review:
            code, clause = "figure.review", "6.5"
            state = State.REVIEW
            if message.startswith("6.5.1"):
                code, clause = "figure.reference_missing", "6.5.1"
                if a.scope == "full" and figure.box is not None and not a.incomplete_text:
                    state = State.FAIL
            a.record(code, clause, state, figure.page, f"Рисунок {figure.number}. {message}", figure.line)
        if not figure.issues and not figure.review:
            a.record("figure.checked", "6.5", State.PASS, figure.page, f"Рисунок {figure.number}: распознанные признаки проверены.", figure.line)
    if len(modes) > 1:
        a.record("figure.scheme", "6.5.4–6.5.6", State.FAIL, book.figures[-1].page, "Смешаны сквозная нумерация и нумерация по разделам.")
    for page_number, i, num in book.dangling_figures:
        state = State.REVIEW if a.scope == "fragment" or a.incomplete_text else State.FAIL
        a.record("figure.dangling", "6.5.1", state, page_number, f"Ссылка на рисунок {num} без распознанной подписи.", i)
    for page_number, i in book.abbreviated_references:
        a.record("figure.abbreviation", "6.5.1", State.FAIL, page_number, "В ссылке использовано сокращение «рис.».", i)
    for page_number, box in book.unmatched_images:
        a.record("figure.unmatched", "6.5", State.REVIEW, page_number, f"Изображение без установленной подписи, координаты {box[0]:.0f}, {box[1]:.0f}.", box=box)
    if not book.figures and not book.unmatched_images:
        a.record("figure.detect", "6.5", State.NA, book.pages[0].number, "Растровые изображения и подписи не обнаружены.")
