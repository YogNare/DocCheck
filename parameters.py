from dataclasses import dataclass
from math import isfinite


@dataclass
class Parameters:
    footer_origin: float | None = None
    header_origin: float | None = None
    tolerance: float = 2
    require_footer: bool = False
    require_header: bool = False
    body_font: str | None = None
    body_size: float | None = None
    first_line_indent: float | None = None

    def __post_init__(self):
        for name in ("footer_origin", "header_origin", "tolerance", "body_size", "first_line_indent"):
            value = getattr(self, name)
            if value is None and name != "tolerance":
                continue
            if type(value) not in (int, float) or not isfinite(value) or value < 0 or (name == "body_size" and value == 0):
                raise ValueError(f"Недопустимое значение поля {name}")
        for name in ("require_footer", "require_header"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"Поле {name} требует true или false")
        if self.body_font is not None and (not isinstance(self.body_font, str) or not self.body_font.strip()):
            raise ValueError("Поле body_font требует непустое имя шрифта")
