from document_rules import check_document_rules
from figure_rules import check_figure_rules
from page_rules import (
    BODY_CODES, FONT_EPS, check_indents, check_pages, check_spacing,
    check_typography_and_margins, page_checks, skipped_body,
)
from pdf_span import family
from results import outcome
from structure_rules import LIST_LETTERS, check_contents, check_lists, check_structure
from tables import check_tables

GOST_RULES = (
    check_pages,
    check_structure,
    check_contents,
    check_tables,
    check_document_rules,
    check_lists,
    check_figure_rules,
)


def evaluate_gost(book, audit):
    for rule in GOST_RULES:
        rule(book, audit)
