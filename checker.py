from collections.abc import Iterable
from dataclasses import replace

from gost_rules import evaluate_gost
from profile_rules import check_profile
from results import Audit, Finding, State
from rule_api import Rule, validate_results


GEOMETRY_CODES = (
    "margin.", "heading.indent", "heading.center", "heading.new_page", "text.indent",
    "text.spacing", "page.number", "table.continuation", "figure.6.5.1",
)


def document_scope(book, requested):
    first = book.pages[0]
    sheet = first.physical
    first_pdf_number = first.number - sheet + 1
    scope = requested or ("full" if first_pdf_number == 1 else "fragment")
    if scope not in ("fragment", "full"):
        raise ValueError("Неизвестный тип документа")
    if scope == "full" and first_pdf_number != 1:
        raise ValueError("Полный отчёт начинается с номера 1")
    return "fragment" if sheet > 1 else scope


def review_rotated_geometry(book, audit):
    rotated = {page.number for page in book.pages if page.rotated}
    if not rotated:
        return
    for index, result in enumerate(audit.results):
        if (result.page in rotated and result.code.startswith(GEOMETRY_CODES)
                and result.state in (State.PASS, State.FAIL)):
            audit.results[index] = replace(
                result, state=State.REVIEW, message="Поворот страницы. " + result.message,
            )


class Checker:
    def __init__(self, parameters=None, *, extra_rules: Iterable[Rule] = ()):
        self.parameters = parameters
        self.extra_rules = tuple(extra_rules)

    def evaluate(self, book, scope=None) -> Audit:
        scope = document_scope(book, scope)
        if not hasattr(book, "paragraphs"):
            book.analyze_layout()

        audit = Audit(scope, custom=self.parameters is not None)
        evaluate_gost(book, audit)
        if self.parameters is not None:
            check_profile(book, audit, self.parameters)
        review_rotated_geometry(book, audit)

        if self.extra_rules:
            audit.extra_rules_start = len(audit.results)
        for rule in self.extra_rules:
            first_result = len(audit.results)
            if rule(book, audit) is not None:
                name = getattr(rule, "__name__", type(rule).__name__)
                raise ValueError(f"Проверка {name} должна добавлять результаты через audit.record и возвращать None")
            validate_results(book, audit.results[first_result:], rule)
        book.last_audit = audit
        return audit

    def check(self, book):
        audit = self.evaluate(book)
        if self.parameters is None:
            yield from (r for r in audit.results if r.state in (State.FAIL, State.REVIEW))
        else:
            boundary = audit.extra_rules_start
            profile_results = audit.results if boundary is None else audit.results[:boundary]
            yield from (r for r in profile_results if r.state == State.FAIL
                        and r.code.startswith(("custom.", "figure.", "toc.")))
            if boundary is not None:
                yield from (r for r in audit.results[boundary:] if r.state in (State.FAIL, State.REVIEW))
