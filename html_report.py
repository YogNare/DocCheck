from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from checker import Checker
from report_data import payload, percent_box  # Сохранён открытый API прежней версии.
from results import Audit, State

ASSETS = Path(__file__).with_name("report_assets")


def scope_label(result):
    if not isinstance(result, Audit):
        return "список замечаний"
    label = "полный отчёт" if result.scope == "full" else "фрагмент"
    if result.custom:
        label += " · дополнительный профиль организации"
    if result.extra_rules_start is not None:
        label += " · авторские проверки"
    return label


def image_lines(encoded, width=96):
    return "\n".join(encoded[start:start + width] for start in range(0, len(encoded), width))


class HtmlReportRenderer:

    def __init__(self, assets=ASSETS):
        self.assets = Path(assets)
        self.templates = Environment(
            loader=FileSystemLoader(self.assets),
            autoescape=select_autoescape(("html",)),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )
        self.templates.policies["json.dumps_kwargs"] = {"ensure_ascii": False, "sort_keys": False}
        self.templates.filters["image_lines"] = image_lines

    def render(self, book, result):
        records = result.results if isinstance(result, Audit) else list(result)
        data = payload(book, records, include_actions=False)
        data["statusNames"] = {state.name: state.value for state in State}
        previews = {}
        for number, page in data["pages"].items():
            element_id = f"preview-{number}"
            previews[element_id] = page["image"]
            page["image"] = element_id
        counts = Counter(record.state for record in records)
        return self.templates.get_template("report.html").render(
            book=book,
            records=records,
            data=data,
            previews=previews,
            counts=counts,
            states=State,
            scope=scope_label(result),
            styles=(self.assets / "style.css").read_text(encoding="utf-8"),
            script=(self.assets / "report.js").read_text(encoding="utf-8"),
        )


def write_html_report(book, path, findings=None):
    """Без findings используется последняя проверка этой книги."""
    result = findings
    if result is None:
        result = book.last_audit or Checker().evaluate(book)
    html = HtmlReportRenderer().render(book, result)
    Path(path).write_text(html, encoding="utf-8")
