"""Turns an uploaded file into plain text notes.

Text and Excel files are read here for free. Everything else goes to Sarvam
Document AI, which reads documents, slides, scans and photos.
"""
import io
import zipfile

from openpyxl import load_workbook
from pypdf import PdfReader

import limits
import sarvam_client
from sarvam_client import SarvamError

MAX_FILE = 25_000_000  # bytes
MAX_PAGES = 20  # Sarvam's limit for one file
MAX_UNZIPPED = 200_000_000  # bytes. A tiny ZIP can hold a huge file and crash the server

OFFICE = "application/vnd.openxmlformats-officedocument."
SARVAM_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "heic": "image/heic",  # iPhone photos
    "webp": "image/webp",
    "gif": "image/gif",
    "bmp": "image/bmp",
    "tif": "image/tiff",
    "tiff": "image/tiff",
    "docx": OFFICE + "wordprocessingml.document",
    "doc": "application/msword",
    "odt": "application/vnd.oasis.opendocument.text",
    "rtf": "application/rtf",
    "pptx": OFFICE + "presentationml.presentation",
    "ppt": "application/vnd.ms-powerpoint",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "html": "text/html",
    "htm": "text/html",
}


def read_notes(name, content, visitor):
    """Return the text of an uploaded file, or explain why it cannot be read.

    Pages that go to Sarvam cost money, so they count towards the visitor's limit.
    """
    if len(content) > MAX_FILE:
        raise SarvamError(f"That file is too big. The limit is {MAX_FILE // 1_000_000} MB.", 400)

    kind = find_kind(name, content)
    pages = 1  # for the kinds where we cannot tell yet
    if kind in ("docx", "pptx", "xlsx"):
        pages = count_slides(content) or 1
    if kind == "pdf":
        pages = count_pdf_pages(content)
    if pages > MAX_PAGES:
        raise SarvamError(f"That file has {pages} pages. The limit is {MAX_PAGES}.", 400)

    if kind == "xlsx":
        return read_excel(content)
    if kind in SARVAM_TYPES:
        with limits.use("pages", visitor, pages):
            text, real_pages = sarvam_client.parse_document("notes." + kind, content, SARVAM_TYPES[kind])
        limits.count_more("pages", visitor, real_pages - pages)
        return text
    return read_text(content)


def find_kind(name, content):
    """Return the kind of file. The first bytes matter more, as a name can be wrong."""
    for start, kind in ((b"%PDF", "pdf"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg")):
        if content.startswith(start):
            return kind
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def count_pdf_pages(content):
    try:
        return len(PdfReader(io.BytesIO(content)).pages)
    except Exception:  # pypdf raises many kinds of error for damaged files
        raise SarvamError("I could not open that PDF. It may be damaged or locked.", 400)


def count_slides(content):
    """Word, PowerPoint and Excel files are really ZIP files. Look inside safely.

    Returns the number of slides, which is 0 for Word and Excel.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            files = archive.infolist()
    except zipfile.BadZipFile:
        raise SarvamError("I could not open that file. It may be damaged or locked.", 400)
    if sum(file.file_size for file in files) > MAX_UNZIPPED:
        raise SarvamError("That file is too big once it is opened.", 400)
    return sum(file.filename.startswith("ppt/slides/slide") for file in files)


def read_excel(content):
    """Read every filled cell. Sarvam cuts off text that is wider than its cell."""
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        rows = [row for sheet in book for row in sheet.iter_rows(values_only=True)]
    except Exception:  # openpyxl raises many kinds of error for damaged files
        raise SarvamError("I could not open that Excel file. It may be damaged or locked.", 400)
    lines = [" | ".join(str(cell) for cell in row if cell is not None) for row in rows]
    return "\n".join(line for line in lines if line)


def read_text(content):
    """Read a text file of any kind, such as .txt, .md, .csv or .v (Verilog)."""
    # Windows sometimes saves text as UTF-16, which starts with these bytes.
    encoding = "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = content.decode(encoding)
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:  # this is not text, for example a video or an app
        raise SarvamError(
            "I cannot read that kind of file. Try a PDF, a photo, Word, PowerPoint, Excel or a text file.",
            400,
        )
    return text
