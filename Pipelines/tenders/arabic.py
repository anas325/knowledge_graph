"""
Read one table cell in Arabic with Tesseract.

On a small crop, Tesseract often returns nothing, or drops a line, for a perfectly clear Arabic cell, and reads the
same cell well once its margin or its size changes. So each cell is read in several ways and the best reading is
kept: the one with the most text read with confidence, or for a number the one most readings agree on.
"""

import os
import subprocess
from collections import Counter

import cv2
import numpy as np
from PIL import Image, ImageOps

from tenders.ocr import OCR_DPI, _png, tessdata_dir

LANGS = "ara+fra"
DOUBT = 50              # words read with less confidence than this count against a reading
AGREE = 0.05            # bonus for each other way of reading that gives the same text
SHADED = 205            # background darker than this is printed shading, whose dots are taken for letters
LINE_GAP, LINE_H = 8, 14    # pixels at 300 dpi: empty rows between two lines, height of the smallest line

Word = tuple[str, float]


def _words(img: Image.Image, cmd: str, psm: int) -> list[Word]:
    r = subprocess.run(
        [cmd, "stdin", "stdout", "-l", LANGS, "--psm", str(psm), "--dpi", str(OCR_DPI), "--tessdata-dir", tessdata_dir(),
         "-c", "tessedit_create_tsv=1"],
        input=_png(img), capture_output=True, timeout=300, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip())
    rows = [line.split("\t") for line in r.stdout.decode("utf-8", "replace").splitlines()[1:]]
    return [(c[11].strip(), float(c[10])) for c in rows if len(c) > 11 and c[0] == "5" and c[11].strip()]


def _score(words: list[Word]) -> float:
    return sum(len(w) * (confidence - DOUBT) for w, confidence in words)


def _text(words: list[Word]) -> str:
    return " ".join(w for w, _ in words)


def _scaled(img: Image.Image, by: float) -> Image.Image:
    return img.resize((max(1, round(img.width * by)), max(1, round(img.height * by))), Image.Resampling.LANCZOS)


def _framed(img: Image.Image, margin: int) -> Image.Image:
    return ImageOps.expand(img, margin, int(np.percentile(np.asarray(img), 80)))


def _lines(img: Image.Image) -> list[tuple[int, int]]:
    """Top and bottom of each line of print."""
    a = np.asarray(img).astype(int)
    ink = (a < np.percentile(a, 80) - 60).sum(1) > 1
    runs: list[list[int]] = []
    for y in np.flatnonzero(ink).tolist():
        if runs and y - runs[-1][1] < LINE_GAP:
            runs[-1][1] = y + 1
        else:
            runs.append([y, y + 1])
    lines = [r for r in runs if r[1] - r[0] >= LINE_H]
    for top, bottom in runs:        # dots and marks belong to the nearest line
        if bottom - top < LINE_H and lines:
            near = min(lines, key=lambda r: min(abs(r[0] - bottom), abs(top - r[1])))
            if min(abs(near[0] - bottom), abs(top - near[1])) < LINE_H:
                near[:] = min(near[0], top), max(near[1], bottom)
    return [(a, b) for a, b in lines]


def _line_by_line(cell: Image.Image, cmd: str) -> list[Word]:
    return [w for top, bottom in _lines(cell) for w in
            _words(_framed(cell.crop((0, max(0, top - 4), cell.width, min(cell.height, bottom + 4))), 20), cmd, 7)]


def best(readings: list[list[Word]]) -> str:
    texts = [_text(r) for r in readings]
    same = Counter(texts)
    if (filled := [t for t in texts if t]) and 2 * sum(
            any(c.isdigit() for c in t) and not any(c.isalpha() for c in t) for t in filled) > len(filled):
        top = max(same[t] for t in filled)
        readings = [r for r, t in zip(readings, texts) if t and same[t] == top]
    return _text(max(readings, key=lambda r: _score(r) * (1 + AGREE * (same[_text(r)] - 1))))


def _unshaded(cell: Image.Image) -> Image.Image:
    a = np.asarray(cell)
    if np.median(a) >= SHADED:
        return cell
    a = cv2.GaussianBlur(a, (7, 7), 0).astype(float)
    dark, light = np.percentile(a, 1), np.percentile(a, 60)
    return Image.fromarray(np.clip((a - dark) / max(light - dark, 1) * 255, 0, 255).astype(np.uint8))


def read_cell(cell: Image.Image, cmd: str) -> str:
    cell = _unshaded(cell)
    small = cell.height < 60
    readings = [_words(_scaled(cell, 2) if small else cell, cmd, 6), _line_by_line(cell, cmd)]
    if (text := _text(readings[0])) and text == _text(readings[1]):
        return text
    readings += [_words(_framed(cell, 60), cmd, 11),
                 _words(_framed(_scaled(cell, 2) if small else cell, 20), cmd, 6),
                 _words(_scaled(cell, 1.5 if small else 2), cmd, 6),
                 _words(_framed(_scaled(cell, 0.75), 20), cmd, 6)]
    if not any(readings):
        readings = [_words(_framed(_scaled(cell, by), 30), cmd, 6) for by in (0.6, 1.5, 3)]
    return best(readings)
