"""
Read ruled tables on a scanned page cell by cell.

Award notices put the winner and the amount in a ruled table. Tesseract reads the words well but
runs the columns together, so the grid is found first (OpenCV), then each cell is read on its own.

table_text() returns one line per table row, each cell labelled with the header(s) above it:
    [TABLE ROW] Concurrent retenu: AATIR MOUP SARL AU | Montant de l'offre retenue: 409 678,80 DHS TTC
Pages with no complete grid (open borders, very faint lines) return ''.
"""

import re
from typing import Callable

import cv2
import numpy as np
from PIL import Image

from common.names import normalize_name

# Sizes in pixels at 300 dpi
MIN_CELL_W, MIN_CELL_H = 70, 45
MAX_CELL_PAGE_SHARE = 0.25    # larger boxes are page frames, not cells
MAX_CELLS = 120               # more than this is noise or a bill of quantities, not an award table
ROW_TOLERANCE = 30            # cells whose tops differ by less are on the same row
MAX_SKEW_DEG = 6
REREAD_SCALE = 0.75           # Tesseract can misread a digit at one size and not at another

Cell = tuple[int, int, int, int]   # x, y, width, height

_HEADER = re.compile(r"concurrent|attributaire|soumissionnaire|montant|resultat|objet|ouverture|achevement")


def _ink(gray: np.ndarray, offset: int) -> np.ndarray:
    return cv2.adaptiveThreshold(255 - gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 31, -offset)


def _deskew(gray: np.ndarray) -> np.ndarray:
    """Turn the page so that its long horizontal lines are level."""
    small = cv2.resize(_ink(gray, 10), None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
    small = cv2.morphologyEx((small > 60).astype(np.uint8) * 255, cv2.MORPH_OPEN, np.ones((1, 25), np.uint8))
    lines = cv2.HoughLinesP(small, 1, np.pi / 900, 150, minLineLength=small.shape[1] // 4, maxLineGap=12)
    if lines is None:
        return gray
    angles = [np.degrees(np.arctan2(y2 - y1, x2 - x1)) for x1, y1, x2, y2 in lines.reshape(-1, 4)]
    angles = [a for a in angles if abs(a) < MAX_SKEW_DEG]
    if not angles:
        return gray
    h, w = gray.shape
    turn = cv2.getRotationMatrix2D((w / 2, h / 2), float(np.median(angles)), 1)
    return cv2.warpAffine(gray, turn, (w, h), borderValue=255)


def _find_rows(gray: np.ndarray, offset: int, close: int, min_h: int = MIN_CELL_H,
               tolerance: int = ROW_TOLERANCE) -> list[list[Cell]]:
    """Cells enclosed by ruled lines, grouped into rows of two or more."""
    ink = _ink(gray, offset)
    across, down = ink, ink
    if close:   # bridge gaps in broken lines
        across = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((1, close), np.uint8))
        down = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((close, 1), np.uint8))
    grid = (cv2.morphologyEx(across, cv2.MORPH_OPEN, np.ones((1, 90), np.uint8))
            | cv2.morphologyEx(down, cv2.MORPH_OPEN, np.ones((70, 1), np.uint8)))
    grid = cv2.dilate(grid, np.ones((7, 7), np.uint8))
    contours, tree = cv2.findContours(255 - grid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    page = gray.shape[0] * gray.shape[1]
    cells = []
    for i, c in enumerate(contours):
        x, y, w, h = cv2.boundingRect(c)
        if (tree[0][i][3] == -1       # a hole is the outline of the whole table, not a cell
                and w >= MIN_CELL_W and h >= min_h and w * h < MAX_CELL_PAGE_SHARE * page
                and cv2.contourArea(c) > 0.6 * w * h):
            cells.append((x, y, w, h))
    rows: list[list[Cell]] = []
    for cell in sorted(cells, key=lambda c: c[1]):
        row = next((r for r in rows if abs(r[0][1] - cell[1]) < tolerance), None)
        if row is None:
            rows.append([cell])
        else:
            row.append(cell)
    return [sorted(r) for r in rows if len(r) > 1]


def _overlap(a: Cell, b: Cell) -> bool:
    """True if the cells share more than a sliver (a quarter of the smaller side) both ways."""
    return all(min(a[i] + a[i + 2], b[i] + b[i + 2]) - max(a[i], b[i]) > 0.25 * min(a[i + 2], b[i + 2])
               for i in (0, 1))


def _labels(cell: Cell, header: list[tuple[Cell, str]]) -> str:
    """Header text above a cell; a merged cell gets every header it spans."""
    x, _, w, _ = cell
    over = [t for (hx, _, hw, _), t in header
            if t and min(x + w, hx + hw) - max(x, hx) > 0.5 * min(w, hw)]
    return " + ".join(over)


_AMOUNT = re.compile(r"\d[\d .,]*\d")


def _amounts_in(cell: str, page_text: str) -> bool:
    """True if every amount in the cell (5 digits or more) also appears in the whole-page text."""
    page = re.sub(r"(?<=\d)[ .,]+(?=\d)", "", page_text)
    amounts = [re.sub(r"\D", "", a) for a in _AMOUNT.findall(cell)]
    return all(a in page for a in amounts if len(a) >= 5)


def table_text(img: Image.Image, read_cell: Callable[[Image.Image], str], page_text: str = "") -> str:
    """Labelled rows of the ruled tables on an upright page, or '' when no grid is found.

    A cell whose amount is not in page_text (the whole-page reading) is read again at a smaller size;
    that reading is used only if the whole page confirms it, so two readings of three must agree.
    """
    gray = _deskew(np.array(img.convert("L")))
    page = Image.fromarray(gray)

    def read(cells: list[Cell]) -> list[str]:
        texts = []
        for x, y, w, h in cells:
            crop = page.crop((x + 3, y + 3, x + w - 3, y + h - 3))
            text = " ".join(read_cell(crop).split())
            if page_text and not _amounts_in(text, page_text):
                smaller = crop.resize((int(crop.width * REREAD_SCALE), int(crop.height * REREAD_SCALE)),
                                      Image.Resampling.LANCZOS)
                again = " ".join(read_cell(smaller).split())
                if _AMOUNT.search(again) and _amounts_in(again, page_text):
                    text = again
            texts.append(text)
        return texts

    # Clean lines, then faint or broken ones. The pass that closes more cells is tried first; the
    # other is the fallback, because the faint pass can also pick up noise.
    grids = [_find_rows(gray, offset, close) for offset, close in ((10, 0), (4, 15))]
    grids = [g for g in grids if 4 <= sum(map(len, g)) <= MAX_CELLS]
    for rows in sorted(grids, key=lambda g: sum(map(len, g)), reverse=True):
        text = _labelled_rows(rows, read)
        if text:
            return text
    return ""


def _labelled_rows(rows: list[list[Cell]], read: Callable[[list[Cell]], list[str]]) -> str:
    all_cells = [c for row in rows for c in row]
    out, header = [], []
    for row in rows:
        texts = read(row)
        if sum(bool(_HEADER.search(normalize_name(t))) for t in texts) >= 2 and not re.search(
                r"\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4}", " ".join(texts)):
            header = list(zip(row, texts))
            continue
        # A column whose cell was not closed (gap in a line) is read from the space under its header.
        top, height = row[0][1], min(h for _, _, _, h in row)
        gaps = [(x, top, w, height) for (x, _, w, _), _ in header
                if not any(_overlap((x, top, w, height), c) for c in all_cells)]
        cells = []
        for cell, text in sorted(zip(row + gaps, texts + read(gaps))):
            label = _labels(cell, header)
            if text or label:
                cells.append(f"{label}: {text or '(empty)'}" if label else text)
        if header and cells:      # boxes before any header are titles, stamps or signature blocks
            out.append("[TABLE ROW] " + " | ".join(cells))
    return "\n".join(out)
