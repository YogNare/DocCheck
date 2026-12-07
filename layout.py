from collections import Counter
from itertools import groupby

import pymupdf

Box = tuple[float, float, float, float]
POINTS_PER_MM = 72 / 25.4
GEOMETRY_TOLERANCE = 2.0
TITLE_SIMILARITY = 0.78
NUMBERED_TITLE_SIMILARITY = 0.68
CAPTION_GAP = 125.0


def bounds(obj) -> Box:
    return obj.x0, obj.y0, obj.x1, obj.y1


def graphics(page):
    sheet = pymupdf.Rect(1, 1, page.cropbox.width - 1, page.cropbox.height - 1)
    paths = []
    for path in page.get_drawings():
        items = path["items"]
        single_rectangle = len(items) == 1 and items[0][0] == "re"
        if path["type"] == "f" and single_rectangle and path["rect"].contains(sheet):
            continue
        paths.append(path)
    if not paths:
        return [], []

    tables = [
        (tuple(table.bbox), table.col_count)
        for table in page.find_tables(paths=paths).tables if table.col_count >= 2
    ]
    regions = [pymupdf.Rect(box) for box, _ in tables]
    shapes = [p for p in paths if not any(region.contains(p["rect"]) for region in regions)]
    if not shapes:
        return tables, []
    vectors = [
        tuple(rect) for rect in page.cluster_drawings(drawings=shapes)
        if rect.width >= 35 and rect.height >= 25
    ]
    return tables, vectors


def reading_order(lines, width):
    ordered = sorted(lines, key=lambda line: (line.y0, line.x0))
    middle = width / 2

    def half(line):
        if line.x1 < middle - 5:
            return -1
        if line.x0 > middle + 5:
            return 1
        return 0

    def candidate(line):
        return line.role == "body" and half(line) != 0 and len(str(line).strip()) >= 12

    result = []
    for possible, rows in groupby(ordered, key=candidate):
        band = list(rows)
        if possible:
            left = [line for line in band if half(line) < 0]
            right = [line for line in band if half(line) > 0]
            if len(left) >= 3 and len(right) >= 3:
                top = max(left[0].y0, right[0].y0)
                bottom = min(left[-1].y1, right[-1].y1)
                if top < bottom:
                    band = left + right
        result.extend(band)
    return result


def text_grids(lines, existing):
    groups = {}
    for line in lines:
        if line.role != "table":
            continue
        x, y = (line.x0 + line.x1) / 2, line.center_y
        if not any(x0 <= x <= x1 and y0 <= y <= y1 for (x0, y0, x1, y1), _ in existing):
            groups.setdefault(line.block, []).append(line)
    for cells in groups.values():
        columns = Counter(round(cell.x0 / 3) for cell in cells)
        column_count = sum(count >= 3 for count in columns.values())
        row_count = len({round(cell.center_y / 2) for cell in cells})
        if row_count >= 3 and column_count >= 2:
            left, top, right, bottom = zip(*(bounds(cell) for cell in cells))
            yield (min(left), min(top), max(right), max(bottom)), column_count
