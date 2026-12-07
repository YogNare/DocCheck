from dataclasses import dataclass
from functools import lru_cache
import re


@dataclass
class PDFSpan:
    text: str
    font: str
    size: float
    x0: float
    y0: float
    x1: float
    y1: float
    origin: tuple[float, float]

    color: int = 0
    flags: int = 0
    em_height: float = 1.15
    char_flags: int = 0

    def __str__(self):
        return self.text


@lru_cache(maxsize=256)
def family(name):
    name = re.sub(r"^[A-Z]{6}\+", "", name).casefold()
    if name.startswith(("timesnewroman", "times new roman")):
        return "times new roman"
    return re.sub(r"[-,](bolditalic|boldoblique|italic|oblique|bold|regular)$", "", name)
