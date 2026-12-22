"""
Read the text of stored tender documents into tender_document_text, one row per page.

- PDFs with a text layer: the text is extracted directly (engine "pdf-text").
- Scanned PDFs and images: pages are rendered at OCR_DPI and read by Tesseract.
- Word .docx: paragraph text (engine "docx-text").
- Zip archives: every PDF, .docx or image inside is handled the same way.

Tesseract must be installed (Windows: `winget install UB-Mannheim.TesseractOCR`).
Language data for fra+ara lives in TESSDATA_PREFIX (default Pipelines/tessdata, gitignored):
download fra/ara/eng/osd.traineddata from github.com/tesseract-ocr/tessdata_fast.

Usage:
    cd Pipelines
    uv run python -m tenders.ocr              # all documents without text for this engine
    uv run python -m tenders.ocr --limit 5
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

from db import pg

OCR_LANGS = "fra+ara"
OCR_DPI = 300
MIN_TEXT_CHARS = 200     # below this a PDF page set counts as scanned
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


def ocr_image(img: Image.Image, cmd: str) -> str:
    buf = io.BytesIO()
    img.convert("L").save(buf, format="PNG")
    r = subprocess.run(
        [cmd, "stdin", "stdout", "-l", OCR_LANGS, "--dpi", str(OCR_DPI),
         "--tessdata-dir", tessdata_dir()],
        input=buf.getvalue(), capture_output=True, timeout=300,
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
                yield "", i, engine, ocr_image(img, cmd)
        return
    if name.lower().endswith(_IMAGE_EXT):
        with Image.open(io.BytesIO(content)) as img:
            yield "", 1, engine, ocr_image(img, cmd)
        return
    # Other formats (.doc, .xls, ...): not handled; reported as skipped.


def pending_documents(conn: psycopg.Connection, engine: str, limit: int | None):
    sql = """
        SELECT d.org_acronyme, d.id_avis, d.file_name, d.content
        FROM tender_documents_raw d
        WHERE NOT EXISTS (
            SELECT 1 FROM tender_document_text t
            WHERE t.org_acronyme = d.org_acronyme AND t.id_avis = d.id_avis
              AND t.engine IN (%s, 'pdf-text', 'docx-text')
        )
        ORDER BY d.fetched_at
    """
    if limit:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, (engine,)).fetchall()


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
    main(ap.parse_args().limit)
