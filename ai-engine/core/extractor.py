"""
Universal Document Extractor
Extracts clean text and structural metadata from PDF, DOCX, TXT, and Source Code files.
The file content decides the format. The file extension is only a hint.
"""

import io
import logging
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Dict, Iterator, List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 2000
MAX_DOCX_XML_BYTES = 60 * 1024 * 1024
OCR_WARNING = "No text layer was found. The PDF is probably a scan, and it needs OCR before analysis."

CODE_EXTENSIONS = frozenset(
    ".py .java .cpp .cc .cxx .hpp .h .c .cs .js .jsx .mjs .ts .tsx .go .rs .php .rb .kt .html .css .sql .sh .json .xml".split()
)
TEXT_EXTENSIONS = frozenset([".txt", ".md", ".markdown", ".csv", ".tex", ".log"])

_WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ALTERNATE_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_CONTROL_BYTES = bytes(set(range(32)) - {9, 10, 12, 13, 27}) + b"\x7f"


class ExtractionError(ValueError):
    """A file that cannot give text. The message is safe to show to a user."""

    status_code = 422


class CorruptFileError(ExtractionError):
    """The format is supported, but this file is damaged, empty, or locked."""


class UnsupportedFileError(ExtractionError):
    """The format is not supported."""

    status_code = 415


def _decode_text(content: bytes) -> Tuple[str, str]:
    """Decodes text bytes and returns the text and the encoding name."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return content.decode("utf-16"), "utf-16"
        except UnicodeDecodeError as exc:
            raise CorruptFileError("The file starts as UTF-16 text but is damaged.") from exc

    # Real text has no NUL and almost no control bytes in these encodings
    sample = content[:65536]
    control_count = len(sample) - len(sample.translate(None, _CONTROL_BYTES))
    if b"\x00" in content or control_count > len(sample) * 0.01:
        raise UnsupportedFileError("This is a binary file of an unsupported type. Use PDF, DOCX, or a text file.")

    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding), "utf-8" if encoding == "utf-8-sig" else encoding
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1"), "latin-1"


def extract_text_from_txt(content: bytes) -> str:
    """Decodes plain text. Raises UnsupportedFileError for binary content."""
    return _decode_text(content)[0]


def _read_pdf(content: bytes) -> Tuple[str, Dict]:
    """Returns the PDF text and its page facts."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise CorruptFileError("The PDF needs a password. Remove the password and try again.")
        page_count = len(reader.pages)
    except ExtractionError:
        raise
    except Exception as exc:
        logger.info("PDF parse failed: %s", exc)
        raise CorruptFileError("The PDF is damaged and could not be read.") from exc
    if page_count > MAX_PDF_PAGES:
        raise CorruptFileError(f"The PDF has {page_count} pages. The limit is {MAX_PDF_PAGES}.")

    pages: List[str] = []
    unreadable: List[int] = []
    for number in range(1, page_count + 1):
        try:
            pages.append(reader.pages[number - 1].extract_text() or "")
        except Exception as exc:
            logger.info("PDF page %d failed: %s", number, exc)
            unreadable.append(number)
    if unreadable and len(unreadable) == page_count:
        raise CorruptFileError("The PDF is damaged. No page could be read.")

    warnings = []
    if unreadable:
        warnings.append(f"These pages could not be read: {', '.join(map(str, unreadable[:20]))}.")
    empty_count = sum(1 for page in pages if not page.strip())
    has_text = empty_count < len(pages)
    if not has_text:
        warnings.append(OCR_WARNING)
    elif empty_count:
        warnings.append(f"{empty_count} of {page_count} pages have no text. They can be scans or images.")
    text = "\n\n".join(pages) if has_text else ""
    return text, {"page_count": page_count, "ocr_required": not has_text, "warnings": warnings}


def extract_text_from_pdf(content: bytes) -> str:
    """Extracts text page-by-page from PDF documents using pypdf."""
    return _read_pdf(content)[0]


def _run_text(node: ET.Element) -> Iterator[str]:
    """Yields the text of one paragraph, without the paragraphs nested in it."""
    for child in node:
        if child.tag in (_WORD_NS + "p", _ALTERNATE_FALLBACK):
            continue
        if child.tag == _WORD_NS + "t":
            yield child.text or ""
        elif child.tag == _WORD_NS + "tab":
            yield "\t"
        elif child.tag in (_WORD_NS + "br", _WORD_NS + "cr"):
            yield "\n"
        else:
            yield from _run_text(child)


def _paragraphs(node: ET.Element) -> Iterator[ET.Element]:
    """Yields each paragraph once. Word stores some text boxes twice, as a fallback copy."""
    for child in node:
        if child.tag == _ALTERNATE_FALLBACK:
            continue
        if child.tag == _WORD_NS + "p":
            yield child
        yield from _paragraphs(child)


def extract_text_from_docx(content: bytes) -> str:
    """Extracts paragraph text from Word .docx documents, tables included."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if archive.getinfo("word/document.xml").file_size > MAX_DOCX_XML_BYTES:
                raise CorruptFileError("The DOCX content is too large.")
            xml_content = archive.read("word/document.xml")
        # Word never writes a DTD. A DTD can hide an entity expansion attack.
        if b"<!DOCTYPE" in xml_content[:4096]:
            raise CorruptFileError("The DOCX content is not valid.")
        root = ET.fromstring(xml_content)
        paragraphs = ["".join(_run_text(p)) for p in _paragraphs(root)]
    except ExtractionError:
        raise
    except Exception as exc:
        logger.info("DOCX parse failed: %s", exc)
        raise CorruptFileError("The DOCX file is damaged and could not be read.") from exc
    return "\n\n".join(p for p in paragraphs if p.strip())


def _is_docx(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return "word/document.xml" in archive.namelist()
    except zipfile.BadZipFile:
        return False


def extract_text_from_file(filename: Optional[str], content: bytes) -> Tuple[str, Dict]:
    """
    Extracts the text of one file.
    Returns:
    1. Extracted raw text
    2. File metadata (type, size, counts, and warnings)

    Raises CorruptFileError or UnsupportedFileError. It never returns placeholder text.
    """
    filename = filename or "upload"
    ext = os.path.splitext(filename)[1].lower()
    if not content:
        raise CorruptFileError("The file is empty.")

    details: Dict = {"warnings": []}
    if b"%PDF-" in content[:1024]:
        file_type = "PDF"
        text, details = _read_pdf(content)
    elif ext == ".pdf":
        raise CorruptFileError("The file has a .pdf name, but its content is not a PDF.")
    elif content.startswith(b"PK\x03\x04") and _is_docx(content):
        file_type = "DOCX"
        text = extract_text_from_docx(content)
        if not text.strip():
            details["warnings"].append("The document has no text. Its content can be images.")
    elif ext == ".docx" and not content.startswith(_OLE_MAGIC):
        raise CorruptFileError("The DOCX file is damaged and could not be read.")
    elif content.startswith(_OLE_MAGIC) or ext == ".doc":
        raise UnsupportedFileError("Old Word .doc files are not supported. Save the file as DOCX or PDF.")
    elif content.startswith(b"{\\rtf"):
        raise UnsupportedFileError("RTF files are not supported. Save the file as DOCX, PDF, or TXT.")
    else:
        text, details["encoding"] = _decode_text(content)
        if ext in CODE_EXTENSIONS:
            file_type = "CODE"
        elif ext in TEXT_EXTENSIONS:
            file_type = "TEXT"
        else:
            file_type = "UNKNOWN/TEXT"

    # Some PDF fonts give unpaired surrogates, which are not valid in a JSON response
    text = re.sub(r"[\ud800-\udfff]", "\ufffd", text)
    return text, {
        "filename": filename,
        "extension": ext,
        "file_type": file_type,
        "size_bytes": len(content),
        "char_count": len(text),
        "word_count": len(text.split()),
        "ocr_required": False,
        **details,
    }
