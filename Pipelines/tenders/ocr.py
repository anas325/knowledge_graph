"""
Read the text of stored tender documents into tender_document_text, one row per page.

- PDFs with a text layer: the text is extracted directly (engine "pdf-text cells v2"), except pages
  that are a full-page image: there the layer is the scanner's own poor OCR, so they are read as scans.
- Scanned PDFs and images: pages are rendered at OCR_DPI and read by Tesseract. Tesseract's
  orientation detection (osd) runs first; a page scanned sideways or upside down is turned
  upright and its engine label gets " rot90" / " rot180" / " rot270".
- Ruled tables on both kinds of page are also read cell by cell (tenders/tables.py); their labelled
  rows come before the page text. "cells" in the engine label means the page was read this way.
- Word .docx: paragraph text (engine "docx-text").
- Zip archives: every PDF, .docx or image inside is handled the same way.

Tesseract must be installed (Windows: `winget install UB-Mannheim.TesseractOCR`).
Language data for fra+ara lives in TESSDATA_PREFIX (default Pipelines/tessdata, gitignored):
download fra/ara/eng/osd.traineddata from github.com/tesseract-ocr/tessdata_fast.

Usage:
    cd Pipelines
    uv run python -m tenders.ocr              # all documents without text for this engine
    uv run python -m tenders.ocr --limit 5
    uv run python -m tenders.ocr --openings   # the extracts of bid-opening minutes instead (tender_opening_text)
"""

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import zipfile
from xml.etree import ElementTree
from pathlib import Path
from typing import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import psycopg
import pypdfium2 as pdfium
from dotenv import load_dotenv
from PIL import Image
from pypdf import PdfReader
from tqdm import tqdm

load_dotenv()

from common.names import normalize_name
from db import pg
from tenders.tables import table_text

OCR_LANGS = "fra+ara"
OCR_DPI = 300
CELL_LANGS = "fra"        # table cells: names, dates and numbers in Latin script
PDF_ENGINE = "pdf-text cells v2"   # v2: disputed amounts are read again (tables.py)
MIN_TEXT_CHARS = 200     # below this a PDF page set counts as scanned
SCAN_IMAGE_SHARE = 0.6   # a page with one image covering more than this is a scan
WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))   # documents read at once
_PDFIUM_LOCK = Lock()    # pdfium is not thread-safe
OSD_MIN_CONFIDENCE = 2.0  # orientation confidence below this: leave the page as it is
_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif")


def tesseract_cmd() -> str:
    cmd = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")
    if not cmd and sys.platform == "win32":
        default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        cmd = str(default) if default.exists() else None
    if not cmd:
        raise SystemExit("Tesseract not found: install it or set TESSERACT_CMD")
    return cmd


def tessdata_dir() -> str:
    return os.getenv("TESSDATA_PREFIX") or str(Path(__file__).parent.parent / "tessdata")


def engine_label(cmd: str) -> str:
    out = subprocess.run([cmd, "--version"], capture_output=True, text=True).stdout
    m = re.search(r"(\d+\.\d+\.\d+)", out)   # "tesseract v5.4.0.20240606" -> "5.4.0"
    return f"tesseract {m.group(1) if m else '?'} {OCR_LANGS} {OCR_DPI}dpi cells v2"


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("L").save(buf, format="PNG", dpi=(OCR_DPI, OCR_DPI))
    return buf.getvalue()


def osd_rotation(img: Image.Image, cmd: str) -> int:
    """Clockwise degrees (0, 90, 180, 270) that make the page upright, per Tesseract's osd."""
    r = subprocess.run(
        [cmd, "stdin", "stdout", "--psm", "0", "--tessdata-dir", tessdata_dir()],
        input=_png(img), capture_output=True, timeout=120,
    )
    out = r.stdout.decode("utf-8", "replace")
    rotate = re.search(r"Rotate:\s*(\d+)", out)
    conf = re.search(r"Orientation confidence:\s*([\d.]+)", out)
    if r.returncode != 0 or not rotate or not conf or float(conf.group(1)) < OSD_MIN_CONFIDENCE:
        return 0   # too little text to tell (osd fails on near-empty pages)
    return int(rotate.group(1)) % 360


_COMMON = set("""de la le les des du et en au aux a pour par sur offre offres montant date commune marche
appel resultat definitif objet retenu concurrent lot plis ouverture travaux royaume maroc province
في من على إلى المملكة المغربية الصفقة طلب العروض""".split())


def word_score(text: str) -> int:
    """How many common French/Arabic notice words the text has: a crude legibility measure."""
    return sum(w in _COMMON for w in re.findall(r"\w+", normalize_name(text)))


def ocr_page(img: Image.Image, cmd: str, engine: str) -> tuple[str, str]:
    """(engine label, text) of one page, turned upright first when osd says so and that reads better."""
    text = ocr_image(img, cmd)
    deg = osd_rotation(img, cmd)
    if deg:
        upright = img.rotate(-deg, expand=True)
        turned = ocr_image(upright, cmd)
        if word_score(turned) > word_score(text):
            return f"{engine} rot{deg}", with_tables(upright, turned, cmd)
        # Tesseract reads some sideways pages as well as upright ones; the table still needs turning.
        return engine, with_tables(img, with_tables(upright, text, cmd), cmd)
    return engine, with_tables(img, text, cmd)


def with_tables(img: Image.Image, text: str, cmd: str) -> str:
    """Page text preceded by its ruled tables, read cell by cell."""
    rows = table_text(img, lambda cell: ocr_image(cell, cmd, CELL_LANGS, psm=6), text)
    return f"{rows}\n\n{text}" if rows else text


def ocr_image(img: Image.Image, cmd: str, langs: str = OCR_LANGS, psm: int = 3) -> str:
    r = subprocess.run(
        [cmd, "stdin", "stdout", "-l", langs, "--psm", str(psm), "--dpi", str(OCR_DPI),
         "--tessdata-dir", tessdata_dir()],
        input=_png(img), capture_output=True, timeout=300,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},   # documents already run in parallel
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip())
    return r.stdout.decode("utf-8", "replace").strip()


def pdf_text_pages(content: bytes) -> list[str] | None:
    """Page texts if the PDF has a real text layer, else None."""
    try:
        pages = [(p.extract_text() or "").strip() for p in PdfReader(io.BytesIO(content)).pages]
    except Exception:
        return None
    return pages if sum(len(p) for p in pages) >= MIN_TEXT_CHARS else None


def pdf_images(content: bytes) -> list[tuple[Image.Image, bool]]:
    """(page image, page is a scan) for every page."""
    out = []
    with _PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(content)
        try:
            for page in pdf:
                width, height = page.get_size()
                scan = False
                for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
                    left, bottom, right, top = obj.get_bounds()
                    scan |= (right - left) * (top - bottom) > SCAN_IMAGE_SHARE * width * height
                out.append((page.render(scale=OCR_DPI / 72).to_pil(), scan))
        finally:
            pdf.close()
    return out


def docx_text(content: bytes) -> str | None:
    """Paragraph text of a Word .docx (a zip with word/document.xml), else None."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if "word/document.xml" not in z.namelist():
                return None
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, ElementTree.ParseError):
        return None
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    lines = []
    for para in root.iter(f"{w}p"):
        line = "".join(t.text or "" for t in para.iter(f"{w}t")).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def read_file(name: str, content: bytes, cmd: str, engine: str) -> Iterator[tuple[str, int, str, str]]:
    """Yield (member, page, engine, text). member is '' for the file itself."""
    text = docx_text(content)
    if text is not None:      # .docx is itself a zip: check it first
        yield "", 1, "docx-text", text
        return
    if zipfile.is_zipfile(io.BytesIO(content)):
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for member in z.namelist():
                if member.endswith("/"):
                    continue
                for _, page, eng, text in read_file(member, z.read(member), cmd, engine):
                    yield member, page, eng, text
        return
    if content.startswith(b"%PDF"):
        pages = pdf_text_pages(content)
        for i, (img, scan) in enumerate(pdf_images(content), 1):
            if pages is None or scan or i > len(pages):
                yield "", i, *ocr_page(img, cmd, engine)
            else:
                yield "", i, PDF_ENGINE, with_tables(img, pages[i - 1], cmd)
        return
    if name.lower().endswith(_IMAGE_EXT):
        with Image.open(io.BytesIO(content)) as img:
            yield "", 1, *ocr_page(img, cmd, engine)
        return
    # Other formats (.doc, .xls, ...): not handled; reported as skipped.


def pending_documents(conn: psycopg.Connection, engine: str, limit: int | None, files: str, texts: str):
    sql = f"""
        SELECT d.org_acronyme, d.id_avis, d.file_name, d.content
        FROM {files} d
        WHERE NOT EXISTS (
            SELECT 1 FROM {texts} t
            WHERE t.org_acronyme = d.org_acronyme AND t.id_avis = d.id_avis
              AND (t.engine IN (%s, 'docx-text') OR t.engine = %s OR t.engine LIKE %s || ' rot%%')
        )
        ORDER BY d.fetched_at
    """
    if limit:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, (PDF_ENGINE, engine, engine)).fetchall()


def main(limit: int | None, openings: bool = False) -> None:
    files, texts = ("tender_opening_files_raw", "tender_opening_text") if openings else ("tender_documents_raw", "tender_document_text")
    cmd = tesseract_cmd()
    engine = engine_label(cmd)
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        docs = pending_documents(conn, engine, limit, files, texts)
        print(f"=== OCR === {len(docs)} documents to read ({engine})")
        done = skipped = failed = 0

        def read(doc):
            org, id_avis, name, content = doc
            try:
                return [(org, id_avis, m, p, e, t.replace("\x00", ""))
                        for m, p, e, t in read_file(name or "", bytes(content), cmd, engine)]
            except Exception as e:      # one bad file must not stop the run; it stays pending
                tqdm.write(f"  [WARN] {org}/{id_avis} {name}: {str(e)[:200]}")
                return None

        pool = ThreadPoolExecutor(WORKERS)
        try:
            for (org, id_avis, name, _), rows in tqdm(zip(docs, pool.map(read, docs)), total=len(docs)):
                if rows is None:
                    failed += 1
                    continue
                if not rows:
                    skipped += 1
                    tqdm.write(f"  [SKIP] {org}/{id_avis} {name}: format not handled")
                    continue
                with conn.transaction(), conn.cursor() as cur:
                    cur.executemany(
                        f"""
                        INSERT INTO {texts} (org_acronyme, id_avis, member, page, engine, text)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT DO NOTHING
                        """,
                        rows,
                    )
                done += 1
        finally:
            pool.shutdown(cancel_futures=True)
        print(f"Done. {done} documents read, {skipped} skipped, {failed} failed.")


if __name__ == "__main__":
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--openings", action="store_true", help="extracts of bid-opening minutes instead of result files")
    args = ap.parse_args()
    main(args.limit, args.openings)
