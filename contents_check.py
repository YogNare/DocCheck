from dataclasses import dataclass
from difflib import SequenceMatcher
import re
import unicodedata

from layout import NUMBERED_TITLE_SIMILARITY, TITLE_SIMILARITY


def clean(text):
    return " ".join(text.replace("\u200b", "").replace("\xad", "").split())


def key(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return " ".join(re.findall(r"\w+", text))


def split_title(text):
    match = re.match(r"^(\d+(?:\.\d+)*)\.?\s+(.+)", text)
    return match.groups() if match else ("", text)


STRUCTURAL = {"введение", "заключение", "список использованных источников", "реферат",
              "термины и определения", "перечень сокращений и обозначений", "список исполнителей"}
TOC_NAMES = {"содержание", "оглавление"}
END_PAGE = re.compile(r"(?:[.…][. …]*|\s+)(\d{1,7})\s*$")
LEADER = re.compile(r"(?:[.…]\s*){2,}\d*\s*$|…\s*\d*\s*$")
APPENDIX = re.compile(r"^ПРИЛОЖЕНИЕ\s+[А-ЯЁA-Z0-9]+(?:\s|$)")


@dataclass
class Entry:
    title: str
    expected: int | None
    actual: int | None = None
    heading: str = ""
    line: int | None = None
    status: str = "Заголовок не найден"
    source_line: int | None = None
    source_page: int | None = None
    leader: bool = True
    end_line: int | None = None
    target_page: int | None = None
    printed: int | None = None


@dataclass
class Heading:
    page: int
    line: int
    title: str
    number: str
    end: int


def mark(line, role):
    if hasattr(line, "role"):
        line.role = role


def body_ids(page):
    if hasattr(page, "body"):
        return page.body
    return range(page.lines.start, page.footer.start)


def continues_contents(values):
    if not values or key(values[0]) in STRUCTURAL or APPENDIX.match(values[0]):
        return False
    if any(LEADER.search(text) for text in values[:4]):
        return True
    return sum(bool(END_PAGE.search(text)) or text.isdecimal() for text in values[:6]) >= 2


def contents_rows(book):
    indices, rows = set(), []
    active = False
    for page in book.pages:
        ids = list(body_ids(page))
        values = [clean(str(book.lines[i])) for i in ids]
        title = next((k for k, t in enumerate(values) if key(t) in TOC_NAMES), None)
        if title is not None:
            active = True
            mark(book.lines[ids[title]], "toc_heading")
            ids, values = ids[title + 1:], values[title + 1:]
        elif not active:
            continue
        elif not continues_contents(values):
            break
        indices.add(page.number)
        for i, t in zip(ids, values):
            mark(book.lines[i], "toc")
            rows.append((page.number, i, t))
    return indices, rows


def read_entries(rows):
    entries = []
    pending = []
    for page, index, text in rows:
        if text.isdecimal() and not pending:
            continue

        match = END_PAGE.search(text)
        if match is None and not text.isdecimal():
            pending.append((page, index, text))
            continue

        start_page, start_line = pending[0][:2] if pending else (page, index)
        parts = [part for _, _, part in pending]
        parts.append(text[:match.start()] if match else "")
        entries.append(Entry(
            title=clean(" ".join(parts)).rstrip(".… "),
            expected=int(match[1] if match else text),
            source_line=start_line,
            source_page=start_page,
            end_line=index,
            leader=bool(LEADER.search(text) or any(LEADER.search(part) for part in parts)),
        ))
        pending.clear()

    if pending:
        start_page, start_line, _ = pending[0]
        title = clean(" ".join(part for _, _, part in pending))
        entries.append(Entry(title, None, source_page=start_page, source_line=start_line, leader=False))
    return entries


def bold(line):
    return any(s.flags & 16 or "bold" in s.font.lower() for s in getattr(line, "spans", ()))


def title_prefixes(titles):
    prefixes = set()
    for title in titles:
        words = title.split()
        prefixes.update(" ".join(words[:end]) for end in range(1, len(words)))
    return prefixes


def complete_known_title(book, ids, position, title, known, prefixes):
    candidate = title
    for next_position in range(position, len(ids)):
        if key(candidate) not in prefixes:
            break
        following = book.lines[ids[next_position]]
        if getattr(following, "role", "body") != "body":
            break
        candidate = clean(candidate + " " + str(following))
        if key(candidate) in known:
            return candidate, next_position + 1
    return title, position


def headings(book, toc_pages, entries):
    wanted = {key(e.title) for e in entries}
    known = STRUCTURAL | wanted
    prefixes = title_prefixes(known)
    result = []
    bibliography = False
    for page in book.pages:
        if page.number in toc_pages:
            continue
        ids = list(body_ids(page))
        pos = 0
        while pos < len(ids):
            i = ids[pos]
            line = book.lines[i]
            text = clean(str(line))
            num, title = split_title(text)
            pos += 1
            if getattr(line, "role", "body") != "body":
                continue
            text, next_pos = complete_known_title(book, ids, pos, text, known, prefixes)
            title_key = key(text)
            appendix = APPENDIX.match(text)
            if title_key not in known and not appendix:
                if not num or not title[0].isupper():
                    continue
                if text.endswith(".") and not text.isupper() and not bold(line):
                    continue
            if title_key in STRUCTURAL or appendix:
                bibliography = title_key == "список использованных источников"
            elif bibliography:
                continue
            start, end = i, ids[next_pos - 1]
            for j in ids[pos - 1:next_pos]:
                mark(book.lines[j], "heading")
            pos = next_pos
            while pos < len(ids) and (num or APPENDIX.match(text)):
                index = ids[pos]
                following = book.lines[index]
                continuation = clean(str(following))
                if getattr(following, "role", "body") != "body":
                    break
                if split_title(continuation)[0] or key(continuation) in known:
                    break
                same_style = (text.isupper() and continuation.isupper()) or (bold(line) and bold(following))
                if not same_style or (hasattr(following, "y0") and following.y0 - book.lines[end].y1 > 15):
                    break
                text += " " + continuation
                mark(following, "heading")
                pos += 1
                end = index
            result.append(Heading(page.number, start, text, num, end))
    return result


@dataclass(frozen=True)
class HeadingMatch:
    heading: Heading
    similarity: float
    same_number: bool
    same_page: bool

    @property
    def rank(self):
        return self.similarity, self.same_number, self.same_page


def match_candidates(entry, indexed, pages, used):
    number, title = split_title(entry.title)
    normalized = key(title)
    candidates = []
    for heading, target_title, _ in indexed:
        if heading.line in used:
            continue
        same_number = heading.number == number
        threshold = NUMBERED_TITLE_SIMILARITY if number and same_number else TITLE_SIMILARITY
        score = 1.0
        if normalized != target_title:
            matcher = SequenceMatcher(None, normalized, target_title, autojunk=False)
            # Обе оценки — верхние границы точного коэффициента сходства.
            if matcher.real_quick_ratio() < threshold or matcher.quick_ratio() < threshold:
                continue
            score = matcher.ratio()
        if score >= threshold:
            printed = getattr(pages[heading.page], "printed", heading.page)
            candidates.append(HeadingMatch(heading, score, same_number, printed == entry.expected))
    return sorted(candidates, key=lambda match: (match.rank, -match.heading.line), reverse=True)


def apply_match(entry, match, page):
    heading = match.heading
    entry.target_page = heading.page
    entry.printed = getattr(page, "printed", heading.page)
    entry.actual = entry.printed if entry.printed is not None else heading.page
    entry.line, entry.heading = heading.line, heading.title

    differences = []
    if not match.same_number:
        differences.append("другой номер раздела")
    if match.similarity < 1:
        differences.append("название отличается")
    if entry.expected is None:
        differences.append("нет страницы в содержании")
    elif entry.actual != entry.expected:
        differences.append("другая страница")
    entry.status = ", ".join(differences).capitalize() if differences else "Совпадает"


def inspect_contents(book):
    toc_pages, rows = contents_rows(book)
    entries = read_entries(rows)
    found = headings(book, toc_pages, entries)
    book.headings, book.toc_pages = found, toc_pages
    book.missing_from_contents = []
    if not toc_pages:
        return None
    pages = {page.number: page for page in book.pages}
    used = set()
    ambiguous = set()
    indexed = [(h, key(split_title(h.title)[1]), key(h.title)) for h in found]
    exact_titles = {full for _, _, full in indexed}
    ordered = sorted(entries, key=lambda entry: key(entry.title) not in exact_titles)
    for entry in ordered:
        candidates = match_candidates(entry, indexed, pages, used)
        if not candidates:
            continue
        best = candidates[0]
        tied = [match.heading.line for match in candidates if match.rank == best.rank]
        if len(tied) > 1:
            ambiguous.update(tied)
            entry.status = "Несколько возможных заголовков"
            continue
        used.add(best.heading.line)
        apply_match(entry, best, pages[best.heading.page])
    matched_lines = used | ambiguous
    required_titles = {"введение", "заключение", "список использованных источников"}
    for heading in found:
        if heading.line in matched_lines:
            continue
        if heading.number or key(heading.title) in required_titles or APPENDIX.match(heading.title):
            book.missing_from_contents.append(heading)
    return entries
