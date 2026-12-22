"""
Read the text of stored tender documents into tender_document_text, one row per page.

- PDFs with a text layer: the text is extracted directly (engine "pdf-text").
- Scanned PDFs and images: pages are rendered at OCR_DPI and read by Tesseract. Tesseract's
  orientation detection (osd) runs first; a page scanned sideways or upside down is turned
  upright and its engine label gets " rot90" / " rot180" / " rot270".
- Word .docx: paragraph text (engine "docx-text").
- Zip archives: every PDF, .docx or image inside is handled the same way.

Tesseract must be installed (Windows: `winget install UB-Mannheim.TesseractOCR`).
Language data for fra+ara lives in TESSDATA_PREFIX (default Pipelines/tessdata, gitignored):
download fra/ara/eng/osd.traineddata from github.com/tesseract-ocr/tessdata_fast.

Usage:
    cd Pipelines
    uv run python -m tenders.ocr              # all documents without text for this engine
    uv run python -m tenders.ocr --limit 5
    uv run python -m tenders.ocr --fix-rotation   # re-read already OCR'd pages that were not upright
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

import psycopg
import pypdfium2 as pdfium
from dotenv import load_dotenv
from PIL import Image
from pypdf import PdfReader
from tqdm import tqdm

load_dotenv()

from common.names import normalize_name
from db import pg

OCR_LANGS = "fra+ara"
OCR_DPI = 300
MIN_TEXT_CHARS = 200     # below this a PDF page set counts as scanned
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
    return f"tesseract {m.group(1) if m else '?'} {OCR_LANGS} {OCR_DPI}dpi"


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
        turned = ocr_image(img.rotate(-deg, expand=True), cmd)
        if word_score(turned) > word_score(text):
            return f"{engine} rot{deg}", turned
    return engine, text


def ocr_image(img: Image.Image, cmd: str) -> str:
    r = subprocess.run(
        [cmd, "stdin", "stdout", "-l", OCR_LANGS, "--dpi", str(OCR_DPI),
         "--tessdata-dir", tessdata_dir()],
        input=_png(img), capture_output=True, timeout=300,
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


def pdf_images(content: bytes) -> Iterator[Image.Image]:
    pdf = pdfium.PdfDocument(content)
    try:
        for page in pdf:
            yield page.render(scale=OCR_DPI / 72).to_pil()
    finally:
        pdf.close()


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
        if pages is not None:
            for i, text in enumerate(pages, 1):
                yield "", i, "pdf-text", text
        else:
            for i, img in enumerate(pdf_images(content), 1):
                yield "", i, *ocr_page(img, cmd, engine)
        return
    if name.lower().endswith(_IMAGE_EXT):
        with Image.open(io.BytesIO(content)) as img:
            yield "", 1, *ocr_page(img, cmd, engine)
        return
    # Other formats (.doc, .xls, ...): not handled; reported as skipped.


def pending_documents(conn: psycopg.Connection, engine: str, limit: int | None):
    sql = """
        SELECT d.org_acronyme, d.id_avis, d.file_name, d.content
        FROM tender_documents_raw d
        WHERE NOT EXISTS (
            SELECT 1 FROM tender_document_text t
            WHERE t.org_acronyme = d.org_acronyme AND t.id_avis = d.id_avis
              AND (t.engine IN ('pdf-text', 'docx-text') OR t.engine = %s OR t.engine LIKE %s || ' rot%%')
        )
        ORDER BY d.fetched_at
    """
    if limit:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, (engine, engine)).fetchall()


def _scanned_pages(name: str, content: bytes) -> Iterator[tuple[str, int, Image.Image]]:
    """(member, page, image) for every page read by OCR (not text-layer PDFs or .docx)."""
    if docx_text(content) is not None:
        return
    if zipfile.is_zipfile(io.BytesIO(content)):
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            for member in z.namelist():
                if not member.endswith("/"):
                    for _, page, img in _scanned_pages(member, z.read(member)):
                        yield member, page, img
        return
    if content.startswith(b"%PDF") and pdf_text_pages(content) is None:
        for i, img in enumerate(pdf_images(content), 1):
            yield "", i, img
    elif name.lower().endswith(_IMAGE_EXT):
        with Image.open(io.BytesIO(content)) as img:
            yield "", 1, img.copy()


def fix_rotation(limit: int | None) -> None:
    """Re-read pages OCR'd before orientation detection existed, when osd says they were not upright.

    The old rows stay (append-only); readers take the rotated text first (tender_document_text_best).
    """
    cmd = tesseract_cmd()
    engine = engine_label(cmd)
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        sql = """
            SELECT d.org_acronyme, d.id_avis, d.file_name, d.content FROM tender_documents_raw d
            WHERE EXISTS (SELECT 1 FROM tender_document_text t WHERE t.org_acronyme = d.org_acronyme
                          AND t.id_avis = d.id_avis AND t.engine = %s)
              AND NOT EXISTS (SELECT 1 FROM tender_document_text t WHERE t.org_acronyme = d.org_acronyme
                              AND t.id_avis = d.id_avis AND t.engine LIKE %s || ' rot%%')
            ORDER BY d.fetched_at
        """ + (f" LIMIT {int(limit)}" if limit else "")
        docs = conn.execute(sql, (engine, engine)).fetchall()
        print(f"=== Orientation check === {len(docs)} OCR'd documents ({engine})")
        fixed = 0
        for org, id_avis, name, content in tqdm(docs):
            old = dict(((m, p), t) for m, p, t in conn.execute(
                "SELECT member, page, text FROM tender_document_text WHERE org_acronyme = %s AND id_avis = %s "
                "AND engine = %s", (org, id_avis, engine)).fetchall())
            for member, page, img in _scanned_pages(name or "", bytes(content)):
                deg = osd_rotation(img, cmd)
                if not deg:
                    continue
                text = ocr_image(img.rotate(-deg, expand=True), cmd).replace("\x00", "")
                if word_score(text) <= word_score(old.get((member, page), "")):
                    continue   # the page was already legible (e.g. landscape pages osd misreads)
                conn.execute(
                    """INSERT INTO tender_document_text (org_acronyme, id_avis, member, page, engine, text)
                       VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (org, id_avis, member, page, f"{engine} rot{deg}", text))
                fixed += 1
                tqdm.write(f"  [ROT {deg}] {org}/{id_avis} {member or name} page {page}")
        print(f"Done. {fixed} pages re-read upright.")


def main(limit: int | None) -> None:
    cmd = tesseract_cmd()
    engine = engine_label(cmd)
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        docs = pending_documents(conn, engine, limit)
        print(f"=== OCR === {len(docs)} documents to read ({engine})")
        done = skipped = 0
        for org, id_avis, name, content in tqdm(docs):
            rows = [(org, id_avis, m, p, e, t.replace("\x00", ""))
                    for m, p, e, t in read_file(name or "", bytes(content), cmd, engine)]
            if not rows:
                skipped += 1
                tqdm.write(f"  [SKIP] {org}/{id_avis} {name}: format not handled")
                continue
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO tender_document_text (org_acronyme, id_avis, member, page, engine, text)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    rows,
                )
            done += 1
        print(f"Done. {done} documents read, {skipped} skipped.")


if __name__ == "__main__":
    if not os.getenv("DATABASE_URL"):
        raise SystemExit("Missing environment variable: DATABASE_URL")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--fix-rotation", action="store_true", help="re-read OCR'd pages that were not upright")
    args = ap.parse_args()
    fix_rotation(args.limit) if args.fix_rotation else main(args.limit)
