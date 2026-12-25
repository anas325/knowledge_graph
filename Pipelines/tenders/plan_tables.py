"""
Read buyers' plan files (tender_plan_files_raw) into text and tables, in reading order.

Every page or sheet becomes a list of blocks, stored as JSON in tender_plan_tables:
    {"text": "a) Prestations de travaux"}          text outside tables
    {"table": [["N°", "Objet", ...], [...]]}       one table, rows of cells
A cell is null when it belongs to a merged cell that started above or to its left.

- Word .docx, Excel .xlsx/.xls: read directly.
- PDF with a text layer: ruled tables found by pdfplumber. Pages with Arabic take their words from
  PDFium, because pdfplumber returns Arabic letters in reverse order.
- Scans and photos: tables are rebuilt from their ruled lines (tenders/ruled.py) and each cell read by Tesseract;
  Arabic cells are read several ways (tenders/arabic.py).
- Zip archives: every file inside. Old Word .doc is not handled and is reported.

Usage:
    cd Pipelines
    uv run python -m tenders.plan_tables [--limit N] [--no-ocr] [--plan ID] [--workers N]
"""

import argparse
import io
import json
import logging
import os
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Iterator
from xml.etree import ElementTree

import numpy as np
import openpyxl
import pdfplumber
import pypdfium2 as pdfium
import xlrd
from dotenv import load_dotenv
from PIL import Image, ImageOps
from pypdf import PdfWriter
from pypdf.generic import RectangleObject
from tqdm import tqdm

load_dotenv()

from db import pg
from tenders import arabic as ar
from tenders.ocr import _PDFIUM_LOCK, WORKERS, ocr_image, osd_rotation, pdf_images, pdf_text_pages, tesseract_cmd
from tenders.ruled import bounds, page_columns, ruled_tables, straighten, without_lines
from tenders.tables import _deskew, _find_rows

VERSION = "plan-tables-v4"      # bump when the reading changes; results are kept per version
TABLE_GAP = 45                  # pixels at 300 dpi between the rows of two different tables
MAX_PLAN_CELLS = 1500
MIN_COLUMN = 8                  # points
MIN_ROW_H = 24                  # plans are denser than award notices: one small line per row
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

Block = dict
logging.getLogger("pdfminer").setLevel(logging.ERROR)


class NotHandled(Exception):
    pass


def _clean(s) -> str:
    return " ".join(str(s).replace("\x00", "").split())


# --- Office files ------------------------------------------------------------------

def _docx(content: bytes) -> list[Block]:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        body = ElementTree.fromstring(z.read("word/document.xml")).find(f"{_W}body")
    text = lambda el: _clean(" ".join("".join(t.text or "" for t in p.iter(f"{_W}t")) for p in el.iter(f"{_W}p")))
    blocks = []
    for el in body:
        if el.tag == f"{_W}tbl":
            rows = []
            for tr in el.iter(f"{_W}tr"):
                cells = []
                for tc in tr.findall(f"{_W}tc"):
                    pr = tc.find(f"{_W}tcPr")
                    merge = pr.find(f"{_W}vMerge") if pr is not None else None
                    span = pr.find(f"{_W}gridSpan") if pr is not None else None
                    below = merge is not None and merge.get(f"{_W}val") != "restart"
                    cells.append(None if below else text(tc))
                    cells += [None] * (int(span.get(f"{_W}val")) - 1 if span is not None else 0)
                rows.append(cells)
            blocks.append({"table": rows})
        elif (t := text(el)):
            blocks.append({"text": t})
    return blocks


def _value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return f"{v:%d/%m/%Y}"
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else f"{v:.2f}"
    return _clean(v)


def _sheet(rows: list[list]) -> list[Block]:
    """Sheet rows as one table, without the empty rows and columns."""
    rows = [r for r in rows if any(c for c in r)]
    keep = [i for i in range(max(map(len, rows), default=0)) if any(i < len(r) and r[i] for r in rows)]
    return [{"table": [[r[i] if i < len(r) else "" for i in keep] for r in rows]}] if rows else []


def _xlsx(content: bytes) -> Iterator[list[Block]]:
    for ws in openpyxl.load_workbook(io.BytesIO(content), data_only=True).worksheets:
        if ws.sheet_state != "visible":
            continue
        rows = [[_value(c.value) for c in r] for r in ws.iter_rows()]
        for m in ws.merged_cells.ranges:
            for r in range(m.min_row, min(m.max_row, len(rows)) + 1):
                for c in range(m.min_col, min(m.max_col, len(rows[r - 1])) + 1):
                    if (r, c) != (m.min_row, m.min_col):
                        rows[r - 1][c - 1] = None
        yield [{"text": f"[feuille] {ws.title}"}] + _sheet(rows)


def _xls(content: bytes) -> Iterator[list[Block]]:
    book = xlrd.open_workbook(file_contents=content)
    for ws in book.sheets():
        if ws.visibility:
            continue
        value = lambda c: _value(xlrd.xldate_as_datetime(c.value, book.datemode) if c.ctype == 3 else c.value)
        yield [{"text": f"[feuille] {ws.name}"}] + _sheet([[value(c) for c in ws.row(i)] for i in range(ws.nrows)])


# --- PDF ---------------------------------------------------------------------------

_ARABIC = re.compile(r"[\u0621-\u064a\ufb50-\ufeff]")


def _fix_rtl(s: str) -> str:
    """Undo two PDFium quirks in right-to-left text: '000,00 700 1' is 1 700 000,00; lam-alef is swapped."""
    groups = s.split()
    if len(groups) > 1 and re.fullmatch(r"\d{3}([.,]\d{2})?", groups[0]) and all(re.fullmatch(r"\d{1,3}", g) for g in groups[1:]) \
            and (re.search(r"[.,]", groups[0]) or groups[0].startswith("0")):
        return " ".join(reversed(groups))
    return re.sub(r"ا([إأ])ل", r"ال\1", s)


def _arabic_reader(page, pdfium_page):
    """Function (x0, top, x1, bottom) -> text for a page with Arabic, else None."""
    if pdfium_page.get_rotation() or not _ARABIC.search(page.extract_text() or ""):
        return None
    words, height = pdfium_page.get_textpage(), pdfium_page.get_height()
    return lambda x0, y0, x1, y1: "\n".join(
        _fix_rtl(_clean(l)) for l in words.get_text_bounded(x0, height - y1, x1, height - y0).splitlines() if l.strip())


def _untile(content: bytes) -> bytes:
    """A sheet printed over several pages often keeps the whole sheet on every page, each showing one tile.
    Returned as a single page large enough to show it all; other PDFs are returned unchanged."""
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        first, last = pdf.pages[0], pdf.pages[-1]
        chars = first.chars
        outside = sum(not (0 <= c["x0"] <= first.width and 0 <= c["top"] <= first.height) for c in chars)
        if first is last or outside < len(chars) / 2 or len(chars) != len(last.chars):
            return content
        right, bottom, height = max(c["x1"] for c in chars), max(c["bottom"] for c in chars), first.height
    writer = PdfWriter()
    writer.append(io.BytesIO(content), pages=(0, 1))
    page = writer.pages[0]
    page.mediabox = page.cropbox = RectangleObject((0, float(height - bottom) - 20, max(float(right), first.width) + 20, float(height)))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _tidy(page) -> None:
    """Remove rounding noise: pdfplumber takes a letter or a line turned by 0.00001 degree for a sideways one."""
    for c in page.chars:
        a, b, c_, d, *_ = c["matrix"]
        c["upright"] = abs(b) + abs(c_) < 0.01 * (abs(a) + abs(d))
    for line in page.lines:
        if abs(line["bottom"] - line["top"]) < 0.1:
            line["bottom"] = line["top"]
        if abs(line["x1"] - line["x0"]) < 0.1:
            line["x1"] = line["x0"]


def _open_table(page, table) -> list[list[str]] | None:
    """Rows of a table drawn with row lines only: its columns are the gaps no letter crosses from top to bottom."""
    if len(table.rows) < 10 or max(len(r.cells) for r in table.rows) > 1:
        return None
    (x0, top, x1, bottom), p = table.bbox, page.bbox
    x0, x1 = max(x0, p[0]), min(x1, p[2])
    used = sorted((c["x0"], c["x1"]) for c in page.chars
                  if x0 <= c["x0"] and c["x1"] <= x1 and top <= c["top"] and c["bottom"] <= bottom and c["text"].strip())
    edges, reach = [x0], used[0][1] if used else x1
    for a, b in used:
        if a - reach > 4:
            edges.append((a + reach) / 2)
        reach = max(reach, b)
    edges.append(x1)
    if len(edges) < 4:
        return None
    bounds = [(r.bbox[1], r.bbox[3]) for r in table.rows]
    # Rows above the first full line (titles, often the first contract) are bounded by shorter lines.
    above = [top]
    for y in sorted({l["top"] for l in page.lines + page.curves if l["x1"] - l["x0"] > 0.2 * (x1 - x0) and l["top"] < top}, reverse=True):
        if 10 < above[-1] - y < 150:
            above.append(y)
    bounds = list(zip(above[:0:-1], above[-2::-1])) + bounds
    return [[_clean(page.within_bbox((a, y0, b, min(y1, p[3]))).extract_text() or "") for a, b in zip(edges, edges[1:])]
            for y0, y1 in bounds]


def _grid(table, arabic) -> list[list[str | None]]:
    """Cells of a ruled table. Column edges closer than MIN_COLUMN are one edge: shaded titles are often drawn
    with thin padding boxes around them, which would otherwise count as columns."""
    xs = sorted({x for row in table.rows for c in row.cells if c for x in (c[0], c[2])})
    column, n = {}, -1
    for i, x in enumerate(xs):
        n += i == 0 or x - xs[i - 1] >= MIN_COLUMN
        column[x] = n
    rows = []
    texts = None if arabic else table.extract()
    for r, row in enumerate(table.rows):
        cells: list[str | None] = [None] * n
        for i, c in enumerate(row.cells):
            if c and column[c[0]] < column[c[2]]:
                text = _clean(arabic(*c) if arabic else texts[r][i] or "")
                cells[column[c[0]]] = f"{cells[column[c[0]]] or ''} {text}".strip()
        rows.append(cells)
    return rows


def _pdf_page(page, arabic=None) -> list[Block]:
    """Ruled tables of a page with a text layer, and the text between them."""
    _tidy(page)
    blocks, top = [], page.bbox[1]
    band = lambda y0, y1: "" if y1 - y0 <= 2 else (
        arabic(page.bbox[0], y0, page.bbox[2], y1) if arabic
        else _clean_lines(page.within_bbox((page.bbox[0], y0, page.bbox[2], y1)).extract_text() or ""))
    for t in sorted(page.find_tables(), key=lambda t: t.bbox[1]):
        rows = _open_table(page, t) or _grid(t, arabic)
        if len(rows[0]) < 3 or t.bbox[1] < top - 5:     # a frame or a box, or one inside another
            continue
        if (text := band(top, max(top, t.bbox[1]))):
            blocks.append({"text": text})
        blocks.append({"table": rows})
        top = min(t.bbox[3], page.bbox[3])
    if (text := band(top, page.bbox[3])):
        blocks.append({"text": text})
    return blocks


def _clean_lines(text: str) -> str:
    return "\n".join(l for l in (_clean(l) for l in text.split("\n")) if l)


def scan_tables(gray: np.ndarray) -> list[list]:
    """Tables made of closed cells: for each, rows of cell boxes (x, y, w, h) by column. The fallback of ruled_tables.

    A box spanning several rows is returned for each of them, so a merged place or month reaches every line.
    """
    grids = [_find_rows(gray, offset, close, MIN_ROW_H, MIN_ROW_H // 2) for offset, close in ((10, 0), (4, 15))]
    grids = [g for g in grids if sum(map(len, g)) <= MAX_PLAN_CELLS]
    rows = sorted(max(grids, key=lambda g: sum(map(len, g)), default=[]), key=lambda r: r[0][1])
    groups: list[list] = []
    bottom = None
    for row in rows:
        if bottom is None or min(c[1] for c in row) - bottom > TABLE_GAP:
            groups.append([])
            bottom = 0
        groups[-1].append(row)
        bottom = max(bottom, max(c[1] + c[3] for c in row))
    tables = []
    for group in groups:
        boxes = [c for row in group for c in row]
        columns = max(group, key=len)
        if len(columns) < 3:
            continue
        table = []
        for row in group:
            y = min(c[1] + c[3] / 2 for c in row)
            table.append([next((b for b in boxes if b[0] <= x + w / 2 <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]), None)
                          for x, _, w, _ in columns])
        tables.append(table)
    return tables


def _scan_page(img: Image.Image, cmd: str) -> list[Block]:
    deg = osd_rotation(img, cmd)
    gray = straighten(_deskew(np.array((img.rotate(-deg, expand=True) if deg else img).convert("L"))))
    page = Image.fromarray(gray)
    # One language per page: with both, stray Arabic letters turn up in French cells.
    sample = ocr_image(page.resize((page.width // 2, page.height // 2)), cmd)
    arabic, latin = (len(re.findall(p, sample)) for p in (r"[\u0621-\u064a]", r"[A-Za-zÀ-ÿ]"))
    langs = "ara+fra" if arabic > latin else "fra"
    read: dict = {None: ""}
    found = ruled_tables(gray, scan_tables(gray))
    blocks, clean = [], Image.fromarray(without_lines(gray, found))
    for left, right, tables in page_columns(found, page.width):
        top, first = 0, len(blocks)
        for table in tables:
            boxes = {b for row in table for b in row if b}
            y0, y1 = bounds(table)
            if y0 - top > 30 and (text := _clean_lines(ocr_image(page.crop((left, top, right, y0)), cmd, langs, 6))):
                blocks.append({"text": text})
            for b in boxes - read.keys():
                x, y, w, h = b
                cell = clean.crop((x, y, x + w, y + h))
                if not _has_ink(cell):
                    read[b] = ""
                    continue
                if arabic > latin:
                    read[b] = _clean(ar.read_cell(cell, cmd))
                    continue
                if h < 60:      # one line of small print: Tesseract reads it better enlarged
                    cell = cell.resize((cell.width * 2, cell.height * 2), Image.Resampling.LANCZOS)
                read[b] = _clean(ocr_image(cell, cmd, langs, 6))
            # In a row, a box already used by the column to its left is one merged cell, not two.
            blocks.append({"table": [[None if i and b and b == row[i - 1] else read[b] for i, b in enumerate(row)]
                                     for row in table]})
            top = y1
        if page.height - top > 60 and (text := _clean_lines(
                ocr_image(page.crop((left, top, right, page.height)), cmd, langs, 6 if len(blocks) > first else 3))):
            blocks.append({"text": text})
    return blocks


def _has_ink(cell: Image.Image) -> bool:
    """False for an empty cell: Tesseract would invent letters from the grain of the paper."""
    a = np.asarray(cell)[4:-4, 4:-4]
    return a.size > 0 and int((a < np.median(a) - 45).sum()) > 25


# --- one file ----------------------------------------------------------------------

def read_plan(name: str, content: bytes, cmd: str | None) -> Iterator[tuple[str, int, str, list[Block]]]:
    """Yield (member, page or sheet number, engine, blocks). Without cmd, pages that need OCR raise NotHandled."""
    if content.startswith(b"%PDF"):
        texts = pdf_text_pages(content)
        if texts and (whole := _untile(content)) is not content:
            content, texts = whole, pdf_text_pages(whole)
        if texts is None and not cmd:
            raise NotHandled("scan")
        images = pdf_images(content)
        if not cmd and any(scan for _, scan in images):
            raise NotHandled("scan")
        pdf = pdfplumber.open(io.BytesIO(content)) if texts else None
        with _PDFIUM_LOCK:
            words = pdfium.PdfDocument(content) if texts else None
        for i, (img, scan) in enumerate(images):
            if texts is None or scan:
                yield "", i + 1, "tesseract", _scan_page(img, cmd)
            else:
                with _PDFIUM_LOCK:
                    blocks = _pdf_page(pdf.pages[i], _arabic_reader(pdf.pages[i], words[i]))
                yield "", i + 1, "pdfplumber", blocks
        return
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        try:
            sheets = list(_xls(content))
        except xlrd.XLRDError as e:
            raise NotHandled("old Word .doc or unreadable .xls") from e
        for i, blocks in enumerate(sheets, 1):
            yield "", i, "xlrd", blocks
        return
    if content.startswith((b"\xff\xd8\xff", b"\x89PNG")):      # photos of the pages
        if not cmd:
            raise NotHandled("scan")
        with Image.open(io.BytesIO(content)) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            if max(img.size) < 3000:        # cell sizes are set for A4 at 300 dpi (3508 pixels high)
                img = img.resize((round(img.width * 3500 / max(img.size)), round(img.height * 3500 / max(img.size))))
            yield "", 1, "tesseract", _scan_page(img, cmd)
        return
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise NotHandled(f"unknown format {content[:8]!r}")
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = z.namelist()
        if "word/document.xml" in names:
            yield "", 1, "docx", _docx(content)
        elif any(n.startswith("xl/workbook") for n in names):
            for i, blocks in enumerate(_xlsx(content), 1):
                yield "", i, "openpyxl", blocks
        else:
            for n in names:
                if not n.endswith(("/", "Thumbs.db", ".DS_Store")) and not n.startswith("__MACOSX"):
                    for _, page, engine, blocks in read_plan(n, z.read(n), cmd):
                        yield n, page, engine, blocks


def main(limit: int | None, ocr: bool, plan: str | None, workers: int = WORKERS) -> None:
    cmd = tesseract_cmd() if ocr else None
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        docs = conn.execute(
            """SELECT f.org_acronyme, f.plan_id, f.file_name, f.content FROM tender_plan_files_raw f
               WHERE NOT EXISTS (SELECT 1 FROM tender_plan_tables t WHERE (t.org_acronyme, t.plan_id, t.version)
                                 = (f.org_acronyme, f.plan_id, %s))
                 AND (%s::text IS NULL OR f.plan_id = %s)
               ORDER BY length(f.content) LIMIT %s""", (VERSION, plan, plan, limit)).fetchall()
        print(f"=== Plan tables === {len(docs)} files to read ({VERSION}{'' if ocr else ', without scans'})")

        def read(doc):
            try:
                return list(read_plan(doc[2] or "", bytes(doc[3]), cmd)), None
            except NotHandled as e:
                return [], str(e)
            except Exception as e:      # one bad file must not stop the run; it stays pending
                return [], f"{type(e).__name__}: {str(e)[:150]}"

        done, skipped = 0, []
        with ThreadPoolExecutor(workers) as pool:
            jobs = {pool.submit(read, doc): doc for doc in docs}
            for job in tqdm(as_completed(jobs), total=len(jobs)):      # saved as soon as read: one slow scan holds up no other
                doc = jobs.pop(job)
                pages, why = job.result()
                if why:
                    skipped.append((doc[1], doc[2], why))
                    continue
                with conn.transaction(), conn.cursor() as cur:
                    cur.executemany(
                        """INSERT INTO tender_plan_tables (org_acronyme, plan_id, member, page, version, engine, blocks)
                           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                        [(doc[0], doc[1], m, p, VERSION, e, json.dumps(b, ensure_ascii=False)) for m, p, e, b in pages])
                done += 1
        print(f"Done. {done} files read, {len(skipped)} not read.")
        for plan_id, name, why in skipped:
            if why != "scan":
                print(f"  {plan_id} {name}: {why}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--no-ocr", action="store_true", help="skip files with scanned pages (fast)")
    ap.add_argument("--plan", help="only this plan_id")
    ap.add_argument("--workers", type=int, default=WORKERS, help="files read at once")
    args = ap.parse_args()
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    main(args.limit, not args.no_ocr, args.plan, args.workers)
