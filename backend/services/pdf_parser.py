"""Native PDF extraction from verified storage bytes. Optional review-only local OCR."""

from hashlib import sha256

import pymupdf as pdf
from PIL import Image

from backend.services.local_ocr import LocalOCR, OCRFailure

from backend.core.exceptions import FileValidationError
from backend.schemas.file import StoredFile
from backend.schemas.parsing import Block, Extraction, Geometry, Issue, Page, ParsedDocument
from backend.services.file_validation_service import FileValidationService

MAX_PAGES = 500
MAX_BLOCKS = 20000
MAX_CHARACTERS = 2000000
MAX_PAGE_OBJECTS = 10000
PREVIEW_EDGE = 1024
NATIVE = Extraction(method="native", engine="pymupdf", version=pdf.__version__)


class _Limit(Exception):
    pass


def _location(page: pdf.Page, rect: pdf.Rect) -> Page:
    width, height = page.rect.width, page.rect.height
    a, b, c, d, e, f = page.rotation_matrix
    geometry = Geometry(
        region=dict(left=rect.x0 / width, top=rect.y0 / height,
                    right=rect.x1 / width, bottom=rect.y1 / height),
        width=width, height=height, unit="pt", rotation=page.rotation,
        transform=(a / width, b / height, c / width, d / height, e / width, f / height),
    )
    return Page(kind="page", page=page.number + 1, geometry=geometry)


def _parts(page: pdf.Page):
    """Return visible rectangles and review codes in displayed page coordinates."""
    bounds = page.rect
    rotation = page.rotation_matrix
    parts = []
    flags = set()
    if page.first_annot is not None or page.first_widget is not None:
        flags.add("annotation_review")
    drawings = pdf.Rect()
    objects = page.get_bboxlog()
    if len(objects) > MAX_PAGE_OBJECTS:
        raise _Limit
    for kind, box, *_ in objects:
        rect = (pdf.Rect(box) * rotation) & bounds
        if rect.is_empty:
            continue
        if kind == "fill-image":
            parts.append((rect, "image", None))
        elif kind == "ignore-text":
            flags.add("hidden_text")
        elif kind not in ("fill-text", "stroke-text"):
            drawings |= rect

    text_page = page.get_textpage(flags=pdf.TEXTFLAGS_BLOCKS & ~pdf.TEXT_PRESERVE_IMAGES)
    raw = text_page.extractBLOCKS()
    if len(raw) + len(parts) > MAX_PAGE_OBJECTS:
        raise _Limit
    # MuPDF can group separate columns as two lines of a single block.
    # Compare consecutive line starts in unrotated text space.
    if any("\n" in item[4].rstrip("\n") for item in raw):
        previous_line = None
        for x0, y0, _, y1, _, block_no, _, word_no in text_page.extractWORDS():
            if word_no != 0:
                continue
            if previous_line is not None:
                number, left, top, bottom = previous_line
                if (number == block_no and y0 < bottom and top < y1
                        and abs(x0 - left) > 2 * (y1 - y0)):
                    flags.add("reading_order_review")
            previous_line = (block_no, x0, y0, y1)
    for x0, y0, x1, y1, text, _, kind in raw:
        if kind != 0 or not text.strip():
            continue
        rect = (pdf.Rect(x0, y0, x1, y1) * rotation) & bounds
        if rect.is_empty:
            flags.add("unlocated_text")
            continue
        if "\ufffd" in text or "\x00" in text:
            flags.add("unreliable_text")
        parts.append((rect, "paragraph", text))

    if not drawings.is_empty:
        parts.append((drawings, "diagram", None))
        flags.add("vector_layout_review")
    if any(kind == "image" for _, kind, _ in parts):
        flags.add("mixed_image_review" if any(text for _, _, text in parts) else "ocr_pending")

    if not parts:
        scale = min(1.0, PREVIEW_EDGE / max(bounds.width, bounds.height))
        preview = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY)
        if flags or objects or preview.samples.strip(b"\xff"):
            flags.add("visual_review")
            parts.append((bounds, "image", None))
        else:
            parts.append((bounds, "blank", None))

    parts.sort(key=lambda part: (part[0].y0, part[0].x0))
    previous = None
    for rect, kind, _ in parts:
        if kind == "paragraph":
            if previous is not None and rect.y0 < previous.y1:
                flags.add("reading_order_review")
            previous = rect
    return parts, sorted(flags)


def _ocr_page(page, ocr, blocks, issues, remaining):
    """Render the displayed page once. Keep OCR alongside native content for review."""
    scale = min(3.0, 3000 / max(page.rect.width, page.rect.height))
    pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csGRAY,
                          alpha=False, annots=False)
    pending = []
    chars = 0
    code = "ocr_no_text"
    try:
        with Image.frombytes("L", (pix.width, pix.height), pix.samples) as image:
            for text, (x, y, right, bottom), extraction in ocr.words(image):
                if not (0 <= x < right <= pix.width and 0 <= y < bottom <= pix.height):
                    raise OCRFailure("ocr_invalid_output")
                chars += len(text)
                if chars > remaining or len(blocks) + len(pending) >= MAX_BLOCKS:
                    raise _Limit
                rect = pdf.Rect(x, y, right, bottom) / scale & page.rect
                if rect.is_empty:
                    raise OCRFailure("ocr_invalid_output")
                index = len(pending) + 1
                info = extraction.model_copy(update={
                    "render_scale": scale, "preprocessing": ("pdf_grayscale", "white_background"),
                })
                pending.append(Block(block_id=f"p{page.number + 1}-ocr-{index}",
                                     order=len(blocks) + index, kind="paragraph", text=text,
                                     location=_location(page, rect), extraction=info))
    except OCRFailure as exc:
        code, chars = exc.code, 0
    else:
        if pending:
            blocks.extend(pending)
            code = "ocr_review_required"
    issues.append(Issue(code=code, severity="review", location=Page(kind="page", page=page.number + 1)))
    return chars


def parse_pdf(stored: StoredFile, content: bytes, *, ocr: LocalOCR | None = None,
              review_page: int | None = None) -> ParsedDocument:
    """Parse one saved PDF. Reject identity mismatches before invoking the reader."""
    if (stored.file_type != "pdf" or stored.mime_type != "application/pdf"
            or stored.file_size != len(content) or stored.file_hash != sha256(content).hexdigest()):
        raise FileValidationError("PDF bytes do not match the stored document.")
    validated = FileValidationService().validate(stored.file_name, content)
    if validated.file_type != "pdf":
        raise FileValidationError("Expected a PDF filename.")
    blocks = []
    issues = []
    characters = 0
    try:
        with pdf.open(stream=content, filetype="pdf") as document:
            if document.page_count > MAX_PAGES:
                raise _Limit
            pages = document
            if review_page is not None:
                if ocr is None or not 1 <= review_page <= document.page_count:
                    raise ValueError("Invalid OCR page.")
                pages = (document[review_page - 1],)
                issues.append(Issue(code="page_review_only", severity="review",
                                    location=Page(kind="page", page=review_page)))
            for page in pages:
                parts, codes = _parts(page)
                if len(blocks) + len(parts) > MAX_BLOCKS:
                    raise _Limit
                scan = ocr is not None and any(kind == "image" for _, kind, _ in parts)
                if scan and "ocr_pending" in codes:
                    codes.remove("ocr_pending")
                for code in codes:
                    issues.append(Issue(code=code, severity="review",
                                        location=Page(kind="page", page=page.number + 1)))
                for index, (rect, kind, text) in enumerate(parts, 1):
                    characters += len(text or "")
                    if characters > MAX_CHARACTERS:
                        raise _Limit
                    blocks.append(Block(
                        block_id=f"p{page.number + 1}-b{index}", order=len(blocks) + 1,
                        kind=kind, text=text, location=_location(page, rect), extraction=NATIVE,
                    ))
                if scan:
                    characters += _ocr_page(page, ocr, blocks, issues, MAX_CHARACTERS - characters)
        status = "partial" if issues else "complete"
    except (_Limit, RuntimeError, ValueError, pdf.FileDataError) as exc:
        code = "pdf_limit_exceeded" if isinstance(exc, _Limit) else "pdf_extraction_failed"
        blocks = []
        issues = [Issue(code=code, severity="error")]
        status = "failed"

    return ParsedDocument(
        document_category=stored.document_category, document_id=stored.document_id,
        file_hash=stored.file_hash, file_type="pdf", parser=NATIVE.engine,
        parser_version=NATIVE.version, config_version="pdf-ocr-v1" if ocr else "pdf-native-v1",
        status=status, blocks=tuple(blocks), issues=tuple(issues),
    )
