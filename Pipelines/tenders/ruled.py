"""
Find the tables of a scanned page from their ruled lines.

tenders/tables.py keeps only cells whose four borders are closed. Plans often have a table cut by the page edge, a
faint line or letters touching a border, and lose rows that way. Here a table is rebuilt from its lines instead: an
upright or a row line counts when it runs through at least half of the table, and two neighbouring cells are one
merged cell when the line between them is missing.
"""

import cv2
import numpy as np

from tenders.tables import _ink

# Pixels at 300 dpi
MIN_ROW, MIN_COLUMN = 24, 35
MAX_THICKNESS = 20          # thicker is shading, a stamp or the shadow of the sheet
SLACK = 13                  # a line may drift this much sideways along the table
MAX_CELLS = 1500
THROUGH = 0.5               # share of the table a line must run through
OPEN = 0.35                 # below this share, two neighbouring cells have no line between them

Box = tuple[int, int, int, int]     # x, y, width, height
Table = list[list[Box]]             # rows of boxes by column; a merged cell is repeated


def _kernel(across: bool, length: int, thick: int = 1) -> np.ndarray:
    return np.ones((thick, length) if across else (length, thick), np.uint8)


def _lines(ink: np.ndarray, across: bool, bridge: int) -> np.ndarray:
    """Long thin strokes in one direction. Pieces are joined only once letters are gone."""
    k = lambda length, thick=1: _kernel(across, length, thick)
    m = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, k(bridge)) if bridge else ink
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k(45))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k(45))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k(110 if across else 70))
    return cv2.subtract(m, cv2.morphologyEx(m, cv2.MORPH_OPEN, k(1, MAX_THICKNESS)))


def straighten(gray: np.ndarray) -> np.ndarray:
    """Undo the slant of a page photographed or scanned at an angle, so that its ruled lines are level and upright.

    The slope of the lines is fitted as a straight function of their position, which describes a page seen in
    perspective; four such lines give the corners to pull back into a rectangle."""
    height, width = gray.shape
    ink = _ink(gray, 10)
    fits = []
    for across, size, breadth in ((True, height, width), (False, width, height)):
        small = cv2.resize(_lines(ink, across, 0), None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
        found = cv2.HoughLinesP((small > 40).astype(np.uint8) * 255, 1, np.pi / 1800, 60, minLineLength=90, maxLineGap=8)
        slopes = []
        for x1, y1, x2, y2 in (found.reshape(-1, 4) * 3.0 if found is not None else ()):
            along, off, at = (x2 - x1, y2 - y1, y1 + (y2 - y1) * (breadth / 2 - x1) / (x2 - x1 or 1)) if across else \
                (y2 - y1, x2 - x1, x1 + (x2 - x1) * (breadth / 2 - y1) / (y2 - y1 or 1))
            if abs(off) < 0.1 * abs(along):
                slopes.append((at, off / along, abs(along)))
        if len(slopes) < 2:
            fits.append((0.0, 0.0))
            continue
        at, slope, weight = np.array(slopes).T
        keep = np.abs(slope - np.median(slope)) < 0.04
        fit = np.array([0.0, np.median(slope)])
        for _ in range(4):
            if keep.sum() < 3 or np.ptp(at[keep]) < 0.3 * size:
                fit = np.array([0.0, np.median(slope[keep]) if keep.any() else 0.0])
                break
            fit = np.polyfit(at[keep], slope[keep], 1, w=np.sqrt(weight[keep]))
            left = np.abs(slope - np.polyval(fit, at))
            keep = left < max(0.002, 2 * np.median(left))
        fits.append(tuple(fit))
    rows, cols = fits
    ends = [np.polyval(f, p) for f, size in ((rows, height), (cols, width)) for p in (0.1 * size, 0.9 * size)]
    if max(map(abs, ends)) < 0.002 or max(map(abs, ends)) > 0.08:
        return gray
    corners, flat = [], []
    for y in (0.1 * height, 0.9 * height):
        for x in (0.1 * width, 0.9 * width):
            a, b = np.polyval(rows, y), np.polyval(cols, x)      # y = Y + a (x - W/2) and x = X + b (y - H/2)
            px = (x + b * (y - a * width / 2 - height / 2)) / (1 - a * b)
            corners.append((px, y + a * (px - width / 2)))
            flat.append((x, y))
    turn = cv2.getPerspectiveTransform(np.float32(corners), np.float32(flat))
    return cv2.warpPerspective(gray, turn, (width, height), flags=cv2.INTER_CUBIC, borderValue=255)


def _centres(share: np.ndarray, least: float = THROUGH, gap: int = 12) -> list[int]:
    """Middle of each stretch where share reaches `least`."""
    runs: list[list[int]] = []
    for i in np.flatnonzero(share >= least):
        if runs and i - runs[-1][-1] <= gap:
            runs[-1].append(i)
        else:
            runs.append([i])
    return [int(np.average(r, weights=share[r])) for r in runs]


def _parts(across: np.ndarray, up: np.ndarray, uprights: int = 2) -> list[tuple[int, int, np.ndarray]]:
    """Cut a group of lines into tables: (first row, last row, its upright lines).

    A fold, a page frame or the edge of the sheet can run through several tables and join them. The group is cut
    where fewer than `uprights` lines are left, and lines that go on beyond the table are dropped.
    """
    count = (np.diff(up.astype(np.int8), axis=1, prepend=0, append=0) == 1).sum(1)
    spans: list[list[int]] = []
    for i in np.flatnonzero(count >= uprights):
        if spans and i - spans[-1][1] <= 25:
            spans[-1][1] = i
        else:
            spans.append([i, i])
    out = []
    for a, b in spans:
        if b - a < 50:
            continue
        inside = up[a:b + 1].copy()
        if len(spans) > 1:
            beyond = np.zeros(up.shape[1], bool)
            for outside in (up[max(0, a - 60):max(0, a - 25)], up[b + 25:b + 60]):
                if len(outside) >= 20:
                    beyond |= outside.mean(0) > 0.8
            inside[:, cv2.dilate(beyond.astype(np.uint8)[None], np.ones((1, 15), np.uint8))[0] > 0] = False
        # More lines at most heights than lines running through: these are still several tables.
        if uprights < 4 and np.median(count[a:b + 1]) > len(_centres(inside.mean(0))) + (uprights - 2):
            finer = _parts(across[a:b + 1], up[a:b + 1], uprights + 1)
            if finer:
                out += [(a + c, a + d, lines) for c, d, lines in finer]
                continue
        out.append((a, b, inside))
    return out


def _stacked(across: np.ndarray, up: np.ndarray) -> list[tuple[int, int]]:
    """Row ranges of the tables that share one frame: cut where the set of columns changes for good."""
    height = len(up)
    ys = [0] + [y for y in _centres(across.mean(1)) if 10 < y < height - 10] + [height]
    xs = [x for x in _centres(up.mean(0), 60 / height) if 20 < x < up.shape[1] - 20]
    bands = []
    for a, b in zip(ys, ys[1:]):
        if b - a >= MIN_ROW:
            bands.append((a, b, {x for x in xs if up[a + 4:b - 4, max(0, x - 3):x + 4].any(1).mean() > 0.8}))
    ranges, start, current, title = [], 0, None, None
    for a, b, cols in bands:
        if not cols:                    # a title across the whole width belongs to the rows below it
            title = a if title is None else title
            continue
        # Two rows in a row agree on the new columns: a merged cell in a single row is not another table.
        after = next((c for p, _, c in bands if p > a and c), cols)
        if current and len(cols & current) < 0.5 * len(cols | current) and len(cols & after) >= 0.8 * len(cols | after):
            cut = a if title is None else title
            ranges.append((start, cut))
            start, current = cut, cols
        elif current is None or len(cols) > len(current):
            current = cols
        title = None
    out = [(max(0, a - 6), min(height, b + 6)) for a, b in ranges + [(start, height)] if b - a >= 2 * MIN_ROW]
    return out or [(0, height)]


def _table(across: np.ndarray, up: np.ndarray, solid: np.ndarray, x: int, y: int) -> Table | None:
    """The cells of one table, given its lines, the unbroken strokes of its rows, and its position on the page."""
    height, width = up.shape
    xs = _centres(up.mean(0))
    if len(xs) < 2:
        return None
    # Merged columns interrupt a row line: it counts when it crosses at least one column from side to side.
    spans = [(a, b) for a, b in zip(xs, xs[1:]) if b - a >= 0.08 * width]
    whole = lambda y: solid[max(0, y - 6):y + 7].any(0)     # bold text can look like a broken line
    ys = [y for y in _centres(across.mean(1), 0.1) if any(whole(y)[a + 5:b - 5].mean() > 0.85 for a, b in spans)
          or across[y].mean() >= THROUGH]
    if len(ys) < 2:
        return None

    def ruled(y0: int, y1: int) -> bool:
        return np.mean([up[y0:y1, max(0, e - 3):e + 4].any(1).mean() > 0.6 for e in xs]) >= 0.6

    # A table cut by the edge of the page: the lines run on, but nothing closes the last row or column.
    if ys[0] > 2 * MIN_ROW and ruled(4, ys[0] - 4):
        ys.insert(0, 0)
    if height - ys[-1] > 2 * MIN_ROW and ruled(ys[-1] + 4, height - 4):
        ys.append(height - 1)
    if xs[0] > 60:
        xs.insert(0, 0)
    if width - xs[-1] > 60:
        xs.append(width - 1)
    xs = [e for i, e in enumerate(xs) if i == 0 or e - xs[i - 1] >= MIN_COLUMN]
    ys = [e for i, e in enumerate(ys) if i == 0 or e - ys[i - 1] >= MIN_ROW]
    rows, cols = len(ys) - 1, len(xs) - 1
    if not 2 <= cols <= 16 or rows < (2 if cols == 2 else 1) or rows * cols > MAX_CELLS:
        return None

    parent = list(range(rows * cols))

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    for r in range(rows):
        for c in range(cols):
            y0, y1, x0, x1 = ys[r] + 5, ys[r + 1] - 5, xs[c] + 5, xs[c + 1] - 5
            if c + 1 < cols and up[y0:y1, max(0, xs[c + 1] - 3):xs[c + 1] + 4].any(1).mean() < OPEN:
                parent[root(r * cols + c + 1)] = root(r * cols + c)
            if r + 1 < rows and across[max(0, ys[r + 1] - 3):ys[r + 1] + 4, x0:x1].any(0).mean() < OPEN:
                parent[root((r + 1) * cols + c)] = root(r * cols + c)
    boxes: dict[int, list[int]] = {}
    for i in range(rows * cols):
        r, c = divmod(i, cols)
        b = boxes.setdefault(root(i), [xs[c], ys[r], xs[c + 1], ys[r + 1]])
        b[:] = min(b[0], xs[c]), min(b[1], ys[r]), max(b[2], xs[c + 1]), max(b[3], ys[r + 1])

    def box(i: int) -> Box:
        x0, y0, x1, y1 = boxes[root(i)]
        return x + x0 + 3, y + y0 + 3, x1 - x0 - 6, y1 - y0 - 6

    return [[box(r * cols + c) for c in range(cols)] for r in range(rows)]


def _read(gray: np.ndarray, offset: int, bridge: int) -> list[Table]:
    ink = _ink(gray, offset)
    across, up = _lines(ink, True, bridge), _lines(ink, False, min(bridge, 7))     # centred text also stacks up
    solid = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, _kernel(True, max(bridge, 1)))
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, _kernel(True, 45)) > 0
    _, label, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(across | up, np.ones((21, 21), np.uint8)))
    across, up = cv2.dilate(across, _kernel(False, SLACK)) > 0, cv2.dilate(up, _kernel(True, SLACK)) > 0
    tables = []
    for n, (x, y, w, h, _) in enumerate(stats[1:].tolist(), 1):
        x, y, w, h = x + 10, y + 10, w - 20, h - 20
        if w < 0.25 * gray.shape[1] or h < 50:
            continue
        own = label[y:y + h, x:x + w] == n
        rows, cols = across[y:y + h, x:x + w] & own, up[y:y + h, x:x + w] & own
        for a, b, inside in _parts(rows, cols):
            used, wide = np.flatnonzero(inside.mean(0) >= THROUGH), rows[a:b + 1]
            if len(used) < 2:
                continue
            # Row lines may reach past the outer uprights when the side of the table is open.
            ends = [np.flatnonzero(r) for r in wide[wide.mean(1) >= 0.3]]
            ends = [e for e in ends if len(e)]
            x0 = min(used[0], int(np.median([e[0] for e in ends])) if ends else used[0])
            x1 = max(used[-1], int(np.median([e[-1] for e in ends])) if ends else used[-1])
            for c, d in _stacked(wide[:, x0:x1 + 1], inside[:, x0:x1 + 1]):
                if table := _table(wide[c:d, x0:x1 + 1], inside[c:d, x0:x1 + 1],
                                   solid[y + a + c:y + a + d, x + x0:x + x1 + 1], x + x0, y + a + c):
                    tables.append(table)
    return tables


def bounds(table: list[list]) -> tuple[int, int]:
    """Top and bottom of a table."""
    boxes = [b for row in table for b in row if b]
    return min(b[1] for b in boxes), max(b[1] + b[3] for b in boxes)


def _sides(table: list[list]) -> tuple[int, int]:
    boxes = [b for row in table for b in row if b]
    return min(b[0] for b in boxes), max(b[0] + b[2] for b in boxes)


def _overlap(a: list[list], b: list[list]) -> bool:
    return all(min(p[1], q[1]) - max(p[0], q[0]) > 10 for p, q in ((bounds(a), bounds(b)), (_sides(a), _sides(b))))


def without_lines(gray: np.ndarray, tables: list[list[list]]) -> np.ndarray:
    """The page with the borders of its cells painted over, so that a cell can be read up to its edge.

    Only along the borders: inside a cell, the long strokes of Arabic letters look like ruled lines.
    """
    ink = _ink(gray, 10)
    lines = cv2.dilate(_lines(ink, True, 0) | _lines(ink, False, 0), np.ones((5, 5), np.uint8))
    borders = np.zeros_like(gray)
    for x, y, w, h in {b for table in tables for row in table for b in row if b}:
        cv2.rectangle(borders, (x, y), (x + w, y + h), 255, 11)
    return np.where((lines > 0) & (borders > 0), np.uint8(np.percentile(gray, 80)), gray)


def _filled(table: list[list]) -> list[list]:
    """The table with a box for each cell that was not closed, from the usual sides of its column and its row."""
    if all(b for row in table for b in row):
        return table
    sides = []
    for i in range(len(table[0])):
        own = [r[i] for r in table if r[i] and r[i] not in (r[i - 1] if i else None, r[i + 1] if i + 1 < len(r) else None)]
        sides.append((int(np.median([b[0] for b in own])), int(np.median([b[2] for b in own]))) if own else None)
    out = []
    for row in table:
        boxes = [b for b in row if b]
        top, bottom = (max(b[1] for b in boxes), min(b[1] + b[3] for b in boxes)) if boxes else (0, 0)
        out.append([b or ((side[0], top, side[1], bottom - top) if side and bottom - top >= MIN_ROW else None)
                    for b, side in zip(row, sides)])
    return out


def ruled_tables(gray: np.ndarray, others: list[list] = ()) -> list[list]:
    """Tables of an upright, level page, in reading order. `others`, found another way, are used where no table is
    rebuilt from the lines."""
    tables = _read(gray, 10, 0)
    # Passes for faint and dotted lines, then the closed cells. Each adds the tables missed so far, and replaces what
    # was found in the same place when it has more complete rows. The first two can take bold text for a line, so
    # they replace only a table found in pieces or without one of its columns.
    passes = [(t, False) for t in _read(gray, 4, 7) + _read(gray, 4, 17)] + [(t, True) for t in others]
    for table, closed in passes:
        same = [t for t in tables if _overlap(t, table)]
        cols = max((len(t[0]) for t in same), default=0)
        cells = [b for row in table for b in row]
        better = (len(table), len(table[0])) > (sum(map(len, same)), cols) and 0 <= len(table[0]) - cols <= 1 \
            and sum(b is None for b in cells) < 0.2 * len(cells)
        if not same or (better and (closed or len(same) > 1 or len(table[0]) > cols)):
            tables = [t for t in tables if not any(t is u for u in same)] + [_filled(table)]
    return [t for _, _, column in page_columns(tables, gray.shape[1]) for t in column]


def page_columns(tables: list[list], width: int) -> list[tuple[int, int, list[list]]]:
    """(left, right, tables from top to bottom) of each half of a page laid out in two columns; else one column."""
    tables = sorted(tables, key=lambda t: bounds(t)[0])
    for cut in sorted(_sides(t)[1] for t in tables):
        left = [t for t in tables if _sides(t)[1] <= cut]
        right = [t for t in tables if _sides(t)[0] >= cut]
        if right and len(left) + len(right) == len(tables) and any(
                min(bounds(a)[1], bounds(b)[1]) - max(bounds(a)[0], bounds(b)[0]) > 50 for a in left for b in right):
            middle = (cut + min(_sides(t)[0] for t in right)) // 2
            return [(0, middle, left), (middle, width, right)]
    return [(0, width, tables)]
