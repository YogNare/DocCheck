from collections import defaultdict
import re
from statistics import median

from contents_check import APPENDIX, clean, key
from results import State

SOURCE_ENTRY = re.compile(r"^(\d{1,7})([.)]?)\s+\S")
CITATION = re.compile(r"\[(\d{1,7}(?:\s*[,–—-]\s*\d{1,7})*)\](?:\s*[–—-]\s*\[(\d{1,7})\])?")
APP_REF = re.compile(r"\bприложени[еяию]\s+([А-ЯЁA-Z]|\d{1,7})\b", re.I)
FORMULA = re.compile(r"^.{0,65}[=≈≡].{0,65}?\s*\(((?:[А-ЯA-Z]\.)?\d+(?:\.\d+)*)\)\s*$")
FORMULA_REF = re.compile(r"\bформул\w*\s+\(((?:[А-ЯA-Z]\.)?\d+(?:\.\d+)*)\)", re.I)
BIBLIOGRAPHY = "список использованных источников"
KEYWORD_LABEL = re.compile(r"^ключевые слова\s*[:–—-]?\s*", re.I)
FOOTNOTE_SIGN = re.compile(r"(?:\d{1,3}|\*{1,3})")


def sections(book):
    starts = {h.line: key(h.title) for h in book.headings}
    result = defaultdict(list)
    current = ""
    for page in book.pages:
        for index in page.body:
            current = starts.get(index, current)
            line = book.lines[index]
            if line.role == "body":
                result[current].append((index, clean(str(line))))
    return result


def citation_numbers(match):
    value = match[1] if match[2] is None else match[1] + "–" + match[2]
    for group in value.split(","):
        numbers = [int(n) for n in re.findall(r"\d+", group)]
        if len(numbers) == 2 and 0 < numbers[1] - numbers[0] <= 1000:
            yield from range(numbers[0], numbers[1] + 1)
        else:
            yield from numbers


def check_bibliography(book, audit, blocks):
    rows = blocks.get(BIBLIOGRAPHY, ())
    entries = {}
    previous = None
    for index, text in rows:
        match = SOURCE_ENTRY.match(text)
        if not match:
            continue
        number = int(match[1])
        expected = 1 if previous is None else previous + 1
        valid = number == expected and match[2] == "." and number not in entries
        audit.record("bibliography.entry", "6.16", State.PASS if valid else State.FAIL,
                     book.lines[index].page.number, f"Номер библиографической записи {match[1]}{match[2]}.",
                     index, expected=f"{expected}.", actual=f"{match[1]}{match[2]}")
        entries.setdefault(number, index)
        previous = number

    first_refs = {}
    for section, items in blocks.items():
        if section != BIBLIOGRAPHY:
            for index, text in items:
                for match in CITATION.finditer(text):
                    for number in citation_numbers(match):
                        first_refs.setdefault(number, index)
    last_target = None
    for number, index in first_refs.items():
        target = entries.get(number)
        page = book.lines[index].page.number
        if target is None:
            state = State.FAIL if rows and audit.scope == "full" and not audit.incomplete_text else State.REVIEW
            audit.record("bibliography.reference", "5.10.2, 6.9", state, page,
                         f"Источник [{number}] не найден в доступном списке.", index)
            continue
        audit.record("bibliography.reference", "5.10.2, 6.9", State.PASS, page,
                     f"Для ссылки [{number}] найдена запись в списке.", index, related=(target,))
        if last_target is not None and target < last_target:
            audit.record("bibliography.order", "6.16", State.FAIL, page,
                         f"Источник [{number}] расположен в списке раньше предыдущего впервые упомянутого источника.",
                         index, related=(target, last_target))
        last_target = target


def check_notes_and_formulas(book, audit, rows):
    formulas, references = {}, []
    for index, text in rows:
        line = book.lines[index]
        page = line.page.number
        note = re.match(r"^(примечание)\b\s*([:–—-]?)\s*(.+)$", text, re.I)
        if note:
            valid = note[1] == "Примечание" and note[2] in {"–", "—"} and note[3][:1].isupper()
            audit.record("note.label", "6.7.2–6.7.3", State.PASS if valid else State.FAIL, page,
                         "После слова «Примечание» ожидаются тире и текст с прописной буквы.", index)
        match = FORMULA.match(text)
        if match:
            number = match[1]
            if number in formulas:
                audit.record("formula.duplicate", "6.8.3", State.REVIEW, page,
                             f"Обозначение ({number}) повторяется. Границы серии не установлены.", index,
                             related=(formulas[number],))
            formulas[number] = index
            following = index + 1
            if following in line.page.body and re.match(r"^где\s*:", str(book.lines[following]).strip(), re.I):
                audit.record("formula.where", "6.8.2", State.FAIL, page, "После слова «где» стоит двоеточие.",
                             following, related=(index,))
        references.extend((index, m[1]) for m in FORMULA_REF.finditer(text))
    for index, number in references:
        target = formulas.get(number)
        message = "Формула найдена." if target is not None else "Формула с таким номером не найдена в текстовом слое."
        audit.record("formula.reference", "6.8.4", State.PASS if target is not None else State.REVIEW,
                     book.lines[index].page.number, f"Ссылка на формулу ({number}). {message}", index,
                     related=() if target is None else (target,))


def check_appendices(book, audit, rows):
    headings = {h.title.split()[1]: h for h in book.headings if APPENDIX.match(h.title)}
    references = {}
    for index, text in rows:
        for match in APP_REF.finditer(text):
            references.setdefault(match[1].upper(), index)
    for label, heading in headings.items():
        if label in set("ЁЗЙОЧЪЫЬIO"):
            audit.record("appendix.label", "6.17.4", State.FAIL, heading.page,
                         f"Буква {label} исключена из обозначений приложений.", heading.line)
        if label not in references:
            audit.record("appendix.reference", "6.17.2", State.REVIEW, heading.page,
                         f"Приложение {label}. Ссылку в основном тексте установить не удалось.", heading.line)
    for label, index in references.items():
        heading = headings.get(label)
        message = "Заголовок найден." if heading else "Заголовок в доступном тексте не найден."
        audit.record("appendix.target", "6.17.2", State.PASS if heading else State.REVIEW,
                     book.lines[index].page.number, f"Ссылка на приложение {label}. {message}", index,
                     related=(heading.line,) if heading else ())


def check_keywords(book, audit, rows):
    if not rows:
        return
    for pos, (index, text) in enumerate(rows):
        if not (KEYWORD_LABEL.match(text) or "," in text and text.isupper()):
            continue
        value = KEYWORD_LABEL.sub("", text)
        end = pos
        while end + 1 < len(rows) and (not value or value.endswith(",")):
            next_index, continuation = rows[end + 1]
            if next_index != rows[end][0] + 1 or not continuation.isupper():
                break
            value += " " + continuation
            end += 1
        count = sum(bool(word.strip()) for word in value.split(","))
        uppercase = value.isupper()
        ends_with_punctuation = value.endswith((".", ","))
        observations = [f"Распознано ключевых слов и словосочетаний: {count}."]
        if not uppercase:
            observations.append("Не распознан набор прописными буквами.")
        if ends_with_punctuation:
            observations.append(f"В конце перечня стоит знак «{value[-1]}».")
        good = 5 <= count <= 15 and uppercase and not ends_with_punctuation
        audit.record("abstract.keywords", "5.3.2.1, 6.12.2", State.PASS if good else State.REVIEW,
                     book.lines[index].page.number, " ".join(observations), index,
                     related=tuple(i for i, _ in rows[pos + 1:end + 1]), expected="5–15", actual=str(count))
        return
    index = rows[0][0]
    audit.record("abstract.keywords", "5.3.2.1", State.REVIEW, book.lines[index].page.number,
                 "Перечень ключевых слов не распознан.", index)


def check_glossaries(book, audit, blocks):
    for name in ("термины и определения", "перечень сокращений и обозначений"):
        previous = ""
        for index, text in blocks.get(name, ()):
            entry = re.match(r"^(.{1,60}?)\s+[–—-]\s+\S", text)
            if entry:
                term = key(entry[1])
                if previous and term < previous:
                    audit.record("glossary.order", "6.14–6.15", State.REVIEW, book.lines[index].page.number,
                                 f"«{entry[1]}» стоит после «{previous}», хотя по алфавиту предшествует ему.", index)
                previous = term


def check_title(book, audit):
    page = book.pages[0]
    rows = [(i, str(book.lines[i])) for i in page.body]
    for label, pattern in [("индекс УДК", r"\bУДК\b"), ("вид отчёта", r"\bОТЧ[ЕЁ]Т\b"),
                           ("год", r"\b(?:19|20)\d{2}\b")]:
        index = next((i for i, text in rows if re.search(pattern, text, re.I)), None)
        found = index is not None
        audit.record("title.details", "5.1, 6.10", State.PASS if found else State.REVIEW, page.number,
                     f"Титульный лист, {label}. " + ("Признак найден." if found else "Реквизит не распознан."), index)


def check_footnotes(book, audit):
    for page in book.pages:
        marks, notes = {}, {}
        for index in page.body:
            line = book.lines[index]
            if line.role != "body":
                continue
            for pos, span in enumerate(line.spans):
                mark = span.text.strip()
                if not (span.flags & 1 and FOOTNOTE_SIGN.fullmatch(mark)):
                    continue
                if pos == 0 and line.center_y > page.height * .65:
                    notes[mark] = index
                elif pos and re.search(r"[а-яёА-ЯЁ]{2,}\s*$", line.spans[pos-1].text):
                    marks.setdefault(mark, index)
        for mark, index in marks.items():
            target = notes.get(mark)
            state = State.PASS if target is not None else State.REVIEW
            message = "Пояснение найдено внизу этого листа." if target is not None else "Пояснение внизу листа не распознано."
            audit.record("footnote.target", "6.7.4", state, page.number,
                         f"Надстрочный знак {mark}. {message}", index, related=() if target is None else (target,))


def check_contents_edges(book, audit):
    by_page = defaultdict(list)
    for entry in book.contents or ():
        if entry.end_line is not None:
            line = book.lines[entry.end_line]
            by_page[line.page.number].append(line)
    for page, lines in by_page.items():
        if len(lines) < 3:
            continue
        right = median(line.visible_right for line in lines)
        for line in lines:
            if abs(line.visible_right - right) > 3:
                audit.record("toc.right", "6.13", State.REVIEW, page,
                             "Номер отклоняется от общего правого края записей более чем на 3 пт.", line.index)


def check_document_rules(book, audit):
    blocks = sections(book)
    rows = sorted(row for group in blocks.values() for row in group)
    if audit.scope == "full":
        check_title(book, audit)
    check_keywords(book, audit, blocks.get("реферат", ()))
    check_glossaries(book, audit, blocks)
    check_bibliography(book, audit, blocks)
    check_notes_and_formulas(book, audit, rows)
    check_appendices(book, audit, rows)
    check_footnotes(book, audit)
    check_contents_edges(book, audit)
