import argparse
import json
import os
from collections import Counter
from importlib import import_module
from pathlib import Path
from tempfile import NamedTemporaryFile

import pymupdf

from checker import Checker
from html_report import write_html_report
from parameters import Parameters
from pdf_book import PDFBook
from results import State
from rule_api import Rule


def load_rule(reference: str) -> Rule:
    module_name, separator, name = reference.partition(":")
    if not separator or not name.isidentifier() or not all(part.isidentifier() for part in module_name.split(".")):
        raise argparse.ArgumentTypeError("Укажите проверку в формате модуль:функция")
    try:
        rule = getattr(import_module(module_name), name)
    except (ImportError, AttributeError) as error:
        raise argparse.ArgumentTypeError(f"Не удалось загрузить проверку {reference}: {error}") from error
    if not callable(rule):
        raise argparse.ArgumentTypeError(f"{reference} должен быть функцией или вызываемым объектом")
    return rule


def argument_parser():
    parser = argparse.ArgumentParser(description="Проверка текстового PDF по ГОСТ 7.32–2017")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("-o", "--output", type=Path, default=Path("report.html"))
    parser.add_argument("--first-page", type=int,
                        help="Номер первого листа исходного PDF до пропуска (для фрагмента по умолчанию 4)")
    parser.add_argument("--start-sheet", type=int, default=1, metavar="N",
                        help="Первый физический лист PDF для проверки (с 1, включительно). Предыдущие листы исключаются.")
    parser.add_argument("--scope", choices=("full", "fragment"), help="Полный отчёт либо фрагмент")
    parser.add_argument("--profile", type=Path, help="Дополнительные требования организации в JSON")
    parser.add_argument("--rule", action="append", type=load_rule, default=[], metavar="МОДУЛЬ:ФУНКЦИЯ",
                        help="Дополнительная проверка Python. Параметр можно повторить")
    parser.add_argument("--strict", action="store_true", help="1 при нарушениях, 3 при неполной проверке без нарушений")
    return parser


def load_profile(path):
    if path is None:
        return None
    settings = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError("Профиль должен быть JSON-объектом")
    return Parameters(**settings)


def protect_inputs(output, *sources):
    target = output.resolve()
    for source in sources:
        if source is None:
            continue
        if source.resolve() == target or (source.exists() and output.exists() and source.samefile(output)):
            raise ValueError("Отчёт совпадает с входным файлом")


def save_report(book, audit, output):
    with NamedTemporaryFile(dir=output.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        write_html_report(book, temporary, audit)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argument_parser()
    args = parser.parse_args(argv)
    try:
        protect_inputs(args.output, args.pdf, args.profile)
        start = args.first_page
        if start is None:
            start = 1 if args.scope == "full" else 4
        if args.scope == "full" and start != 1:
            raise ValueError("Для полного отчёта первый лист имеет номер 1")
        checker = Checker(load_profile(args.profile), extra_rules=args.rule)
        book = PDFBook(args.pdf, start, start_sheet=args.start_sheet)
        audit = checker.evaluate(book, args.scope)
        save_report(book, audit, args.output)
    except (OSError, ValueError, TypeError, pymupdf.FileDataError) as error:
        parser.error(str(error))

    counts = Counter(result.state for result in audit.results)
    print(f"{args.output} · нарушений: {counts[State.FAIL]} · не удалось проверить: {counts[State.REVIEW]}"
          f" · рекомендаций: {counts[State.ADVICE]}")
    return audit.strict_code if args.strict else 0


if __name__ == "__main__":
    raise SystemExit(main())
