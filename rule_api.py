from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from results import State

if TYPE_CHECKING:
    from pdf_book import PDFBook
    from results import Audit


class Rule(Protocol):

    def __call__(self, book: PDFBook, audit: Audit, /) -> None: ...


def validate_results(book: PDFBook, findings, rule: Rule) -> None:
    pages = {page.number for page in book.pages}
    for result in findings:
        error = None
        if not isinstance(result.state, State):
            error = "статус должен быть одним из значений State"
        elif result.page not in pages:
            error = f"в документе нет страницы {result.page}"
        else:
            indices = result.related if result.line is None else (result.line, *result.related)
            for index in indices:
                if type(index) is not int or not 0 <= index < len(book.lines):
                    error = f"в документе нет строки с индексом {index}"
                    break
            if error is None and result.line is not None and book.lines[result.line].page.number != result.page:
                error = f"строка {result.line} находится на другой странице"
        if error:
            name = getattr(rule, "__name__", type(rule).__name__)
            raise ValueError(f"Проверка {name}, код {result.code}: {error}")
