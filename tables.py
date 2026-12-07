from dataclasses import dataclass
import re

from results import State
from layout import Box

LABEL = re.compile(r"^(Таблица|Продолжение таблицы)\s+((?:[А-ЯA-Z]\.)?\d+(?:\.\d+)*)(?!\d)\s*(.*)$", re.I)
REF = re.compile(r"\bтаблиц(?:е|у|ы|а|ей)\s+((?:[А-ЯA-Z]\.)?\d+(?:\.\d+)*)", re.I)


@dataclass
class Table:
    page: int
    box: Box
    columns: int
    number: str | None
    label: int | None
    continuation: bool
    previous_number: str | None = None
    previous_label: int | None = None


def labels_on_page(book, page):
    labels = []
    for index in page.body:
        line = book.lines[index]
        if line.role in ("table", "toc", "graphic"):
            continue
        match = LABEL.match(str(line).strip())
        if match:
            labels.append((index, match))
    return labels


def label_above_grid(book, labels, used, box):
    left, top, right, _ = box
    for index, match in reversed(labels):
        line = book.lines[index]
        overlaps = min(right, line.x1) > max(left, line.x0)
        if index not in used and overlaps and -3 <= top - line.y1 < 65:
            return index, match
    return None, None


def preceding_table(previous, box, columns, previous_height, height):
    if box[1] >= height * .18:
        return None
    for table in reversed(previous):
        same_edges = abs(table.box[0] - box[0]) < 8 and abs(table.box[2] - box[2]) < 8
        reaches_bottom = table.box[3] > previous_height * .82
        if table.number and table.columns == columns and same_edges and reaches_bottom:
            return table
    return None


def mark_table_label(book, page, index, top):
    first = book.lines[index]
    first.role = "table_caption"
    for following in range(index + 1, page.body.stop):
        line = book.lines[following]
        if line.block != first.block or line.y0 >= top or line.role != "body":
            break
        line.role = "table_caption"


def inspect_tables(book):
    book.unbound_table_labels = []
    tables, previous = [], []
    previous_height = 0
    for page in book.pages:
        current, used = [], set()
        labels = labels_on_page(book, page)
        for box, columns in sorted(page.tables, key=lambda grid: grid[0][1]):
            prior = preceding_table(previous, box, columns, previous_height, page.height)
            index, match = label_above_grid(book, labels, used, box)
            if match is None:
                number = prior.number if prior else None
                continuation = prior is not None
            else:
                number = match[2]
                continuation = match[1].lower().startswith("продолжение")
                used.add(index)
                mark_table_label(book, page, index, box[1])
            current.append(Table(
                page=page.number, box=box, columns=columns, number=number, label=index,
                continuation=continuation, previous_number=prior.number if prior else None,
                previous_label=prior.label if prior else None,
            ))
        for index, match in labels:
            if index not in used:
                book.lines[index].role = "table_caption"
                book.unbound_table_labels.append((page.number, index, match[2]))
        tables.extend(current)
        previous, previous_height = current, page.height
    return tables


def _check_continuation(table, label_text, audit):
    if table.previous_number is None:
        state = State.REVIEW
        message = f"{label_text}. Предыдущая часть с сопоставимой сеткой не установлена."
    elif table.previous_number != table.number:
        state = State.FAIL
        message = f"{label_text}. На предыдущем листе эта сетка обозначена как таблица {table.previous_number}."
    else:
        state = State.PASS
        message = label_text
    audit.record(
        "table.continuation", "6.6.3", state, table.page, message, table.label,
        related=(table.previous_label,) if table.previous_label is not None else (),
        expected=table.previous_number or "", actual=table.number,
    )


def _check_table_label(table, text, audit):
    tail = LABEL.match(text)[3]
    problems = []
    if tail and not re.match(r"^[–—]\s*\S", tail):
        problems.append("после номера не распознано тире с названием")
    if tail.endswith("."):
        problems.append("в конце названия стоит точка")
    message = f"Таблица {table.number}: {', '.join(problems)}." if problems else text
    audit.record("table.label", "6.6.3", State.FAIL if problems else State.PASS,
                 table.page, message, table.label)

    name = tail.lstrip("–—.- ").strip()
    if name[:1].islower():
        audit.record("table.case", "6.6.3", State.FAIL, table.page,
                     "Название таблицы начинается со строчной буквы.", table.label)


def check_tables(book, audit):
    first_mentions = {}
    for page in book.pages:
        for index in page.body:
            line = book.lines[index]
            if line.role == "body":
                for mention in REF.finditer(str(line)):
                    first_mentions.setdefault(mention[1], (page.number, index))

    for page, index, number in book.unbound_table_labels:
        audit.record("table.unbound", "6.6", State.REVIEW, page,
                     f"Обозначение таблицы {number} не связано с сеткой.", index)
    if not book.table_objects and not book.unbound_table_labels:
        audit.record("table.detect", "6.6", State.NA, book.pages[0].number,
                     "Табличные сетки не обнаружены. Безрамочные таблицы требуют просмотра.")

    last_number = {}
    for table in book.table_objects:
        if table.label is None:
            if table.continuation:
                audit.record("table.continuation", "6.6.3", State.FAIL, table.page,
                             f"Продолжение таблицы {table.number} без обозначения над сеткой.", box=table.box)
            else:
                audit.record("table.label", "6.6", State.REVIEW, table.page,
                             "У сетки нет распознанного обозначения таблицы.", box=table.box)
            continue

        text = str(book.lines[table.label]).strip()
        if table.continuation:
            _check_continuation(table, text, audit)
            continue

        series, _, suffix = table.number.rpartition(".")
        number = int(suffix)
        if series in last_number or audit.scope == "full":
            expected = last_number.get(series, 0) + 1
            audit.record("table.sequence", "6.6.4", State.PASS if number == expected else State.FAIL,
                         table.page, f"Таблица {table.number}. Ожидаемый порядковый номер {expected}.", table.label)
        last_number[series] = number
        _check_table_label(table, text, audit)

        mention = first_mentions.get(table.number)
        if mention is None:
            state, message, related = State.REVIEW, "Ссылка не найдена.", ()
        else:
            page, index = mention
            nearby = table.page - page in (0, 1) and index < table.label
            state = State.PASS if nearby else State.FAIL
            message = f"Первое упоминание на стр. {page}."
            related = (index,)
        audit.record("table.reference", "6.6.2", state, table.page,
                     f"Таблица {table.number}. {message}", table.label, related=related)
