from dataclasses import dataclass, field
from enum import StrEnum
from layout import Box


class State(StrEnum):
    PASS = "Соответствует"
    FAIL = "Нарушение"
    REVIEW = "Не удалось проверить"
    NA = "Неприменимо"
    ADVICE = "Рекомендация"


@dataclass(frozen=True)
class Finding:
    page: int
    message: str
    line: int | None = None
    code: str = "custom"
    clause: str = "Профиль организации"
    state: State = State.FAIL
    box: Box | None = None
    related: tuple[int, ...] = ()
    expected: str = ""
    actual: str = ""
    title: str = ""
    action: str = ""


@dataclass
class Audit:
    scope: str
    results: list[Finding] = field(default_factory=list)
    custom: bool = False
    extra_rules_start: int | None = None

    def record(
        self, code: str, clause: str, state: State, page: int, message: str,
        line: int | None = None, *, box: Box | None = None, related=(),
        expected: str = "", actual: str = "", title: str = "", action: str = "",
    ) -> None:
        finding = Finding(
            code=code, clause=clause, state=state, page=page, message=message,
            line=line, box=box, related=tuple(related), expected=expected, actual=actual,
            title=title, action=action,
        )
        self.results.append(finding)

    @property
    def incomplete_text(self):
        return any(r.code == "text.layer" and r.state == State.REVIEW for r in self.results)

    @property
    def strict_code(self):
        if any(r.state == State.FAIL for r in self.results):
            return 1
        return 3 if any(r.state == State.REVIEW for r in self.results) else 0


MANUAL = {
    "5.1–5.3, 6.10–6.12": "Реквизиты титульного листа, исполнители и содержание реферата.",
    "5.5–5.11, 6.14–6.17": "Термины, сокращения, содержательная полнота, библиография и оформление приложений.",
    "6.1": "Параметры исходного редактора, качество печати и физический носитель.",
    "6.2–6.4": "Подчёркивание, переносы, все уровни и исключения для книг и перечислений.",
    "6.5–6.6": "ЕСКД, сложная векторная графика, вложенные и безрамочные таблицы, оформление всех ячеек.",
    "6.7–6.9": "Нераспознанные и графические формулы, положение сносок, полнота пояснений и библиографических ссылок.",
    "5.4, 6.13": "Многокнижное содержание, отступы уровней и выравнивание номеров при неоднородной вёрстке.",
}


def outcome(a, code, clause, page, good, message, line=None, **evidence):
    a.record(code, clause, State.PASS if good else State.FAIL, page, message, line, **evidence)
