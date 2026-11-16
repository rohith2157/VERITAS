"""
Veritas document capture.

Reads text from an image with Tesseract OCR when this server has pytesseract and the tesseract
program. Reads the text layer of a PDF without OCR. When no OCR engine is installed, it raises
OcrUnavailable. It never returns sample text.
"""

import base64
import binascii
import io
import os
import re
import warnings
from typing import Any, Dict, List, Optional, Tuple

from core.extractor import extract_text_from_file

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_OCR_PAGES = 20
OCR_TIMEOUT_SECONDS = 60
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


class OcrError(Exception):
    """A failed request. `status` is the HTTP status for the route."""

    status = 400


class OcrTooLarge(OcrError):
    status = 413


class OcrUnsupported(OcrError):
    status = 415


class OcrUnavailable(OcrError):
    status = 501


def _load_engine() -> Any:
    """Returns pytesseract when the library and the tesseract program both work."""
    try:
        import pytesseract
    except ImportError as exc:
        raise OcrUnavailable(
            "No OCR engine is installed on this server. Install the tesseract program and the pytesseract package."
        ) from exc
    try:
        pytesseract.get_tesseract_version()
    except (Exception, SystemExit) as exc:
        raise OcrUnavailable("The pytesseract package is installed, but the tesseract program was not found.") from exc
    return pytesseract


def decode_base64(data: Optional[str]) -> bytes:
    """Decodes base64 or a data URL. Checks the size before it decodes."""
    if not data or not data.strip():
        raise OcrError("Send the file content in base64_data.")
    if len(data) > MAX_FILE_BYTES * 4 // 3 + 100_000:
        raise OcrTooLarge(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    head = re.match(r"\s{0,20}data:[^,]{0,200},", data)
    compact = re.sub(r"\s+", "", data[head.end():] if head else data)
    try:
        content = base64.b64decode(compact + "=" * (-len(compact) % 4), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise OcrError("base64_data is not valid base64.") from exc
    if not content:
        raise OcrError("The file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise OcrTooLarge(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    return content


def _open_image(content: bytes) -> Any:
    from PIL import Image

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(content))
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise OcrTooLarge(f"The image has more than {MAX_IMAGE_PIXELS // 1_000_000} million pixels.")
        return image.convert("RGB")
    except OcrError:
        raise
    except Exception as exc:
        raise OcrError("The file is not a readable image.") from exc


def _recognise(engine: Any, image: Any) -> Tuple[str, List[float]]:
    """Runs OCR once. Returns the text with its line breaks and the word confidences."""
    try:
        data = engine.image_to_data(image, output_type=engine.Output.DICT, timeout=OCR_TIMEOUT_SECONDS)
    except RuntimeError as exc:
        raise OcrError(f"OCR failed or took more than {OCR_TIMEOUT_SECONDS} seconds.") from exc
    lines: Dict[Tuple[int, int, int], List[str]] = {}
    confidences = []
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        lines.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(word)
        if float(data["conf"][i]) >= 0:
            confidences.append(float(data["conf"][i]))
    return "\n".join(" ".join(words) for words in lines.values()), confidences


def _scanned_pages(content: bytes) -> Tuple[List[Any], int]:
    """Returns the page images of a scanned PDF, up to the page limit, and the number of pages."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    images = []
    for page in reader.pages[:MAX_OCR_PAGES]:
        images.extend(_open_image(item.data) for item in page.images)
    return images, len(reader.pages)


def process_document_ocr(
    filename: str,
    raw_content: Optional[bytes] = None,
    base64_data: Optional[str] = None,
) -> Dict[str, Any]:
    """Extracts text from an image or a PDF. Raises OcrError when it cannot."""
    extension = os.path.splitext(filename)[1].lower()
    if extension not in IMAGE_TYPES and extension != ".pdf":
        raise OcrUnsupported("Send an image (PNG, JPG, WEBP, TIFF, BMP) or a PDF. For other files, use /api/v1/extract-text.")
    # An image always needs the engine, so report a missing engine first.
    engine = _load_engine() if extension in IMAGE_TYPES else None
    content = raw_content if raw_content is not None else decode_base64(base64_data)
    if len(content) > MAX_FILE_BYTES:
        raise OcrTooLarge(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")

    notes: List[str] = []
    if engine is None:
        try:
            text, _ = extract_text_from_file(filename, content)
        except ValueError as exc:
            raise OcrError("The PDF could not be read. It can be damaged or have a password.") from exc
        if text.strip():
            return _result(filename, "PDF_TEXT_LAYER", text, None, False, ["The PDF has a text layer, so no OCR was needed."])
        try:
            engine = _load_engine()
        except OcrUnavailable as exc:
            raise OcrUnavailable(f"This PDF has no text layer, so it needs OCR. {exc}") from exc
        try:
            images, pages = _scanned_pages(content)
        except OcrError:
            raise
        except Exception as exc:
            raise OcrError("The page images of this PDF could not be read.") from exc
        if pages > MAX_OCR_PAGES:
            notes.append(f"Only the first {MAX_OCR_PAGES} of {pages} pages were read.")
        kind = "SCANNED_PDF"
    else:
        images, kind = [_open_image(content)], "IMAGE"

    texts, confidences = [], []
    for image in images:
        text, scores = _recognise(engine, image)
        texts.append(text)
        confidences.extend(scores)
    text = "\n\n".join(t for t in texts if t)
    if not text:
        notes.append("OCR ran and found no text.")
    notes.append("OCR makes mistakes. Compare the text with the original before you use it.")
    confidence = round(sum(confidences) / len(confidences), 1) if confidences else None
    return _result(filename, kind, text, confidence, True, notes)


def _result(filename: str, kind: str, text: str, confidence: Optional[float], ocr: bool, notes: List[str]) -> Dict[str, Any]:
    return {
        "status": "success",
        "filename": filename,
        "format": kind,
        "ocr_performed": ocr,
        "engine": "tesseract" if ocr else None,
        "ocr_confidence": confidence,
        "extracted_text": text,
        "char_count": len(text),
        "notes": notes,
    }
