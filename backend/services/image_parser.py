"""Native image inventory and optional local OCR for review."""

from hashlib import sha256
from io import BytesIO

import PIL
from PIL import Image, ImageOps

from backend.ai.contracts import Region
from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import Block, Extraction, Frame, Geometry, Issue, ParsedDocument
from backend.services.file_validation_service import FileValidationService
from backend.services.image_validation import MAX_PAGES
from backend.services.local_ocr import LocalOCR, OCRFailure

FORMATS = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "tif": "TIFF", "tiff": "TIFF"}
NATIVE = Extraction(method="native", engine="Pillow", version=PIL.__version__)
MAX_WORDS = 20000
MAX_CHARACTERS = 2000000
# Map original normalized coordinates to upright coordinates, including reflections.
TRANSFORMS = {
    1: (1, 0, 0, 1, 0, 0), 2: (-1, 0, 0, 1, 1, 0),
    3: (-1, 0, 0, -1, 1, 1), 4: (1, 0, 0, -1, 0, 1),
    5: (0, 1, 1, 0, 0, 0), 6: (0, 1, -1, 0, 1, 0),
    7: (0, -1, -1, 0, 1, 1), 8: (0, -1, 1, 0, 0, 1),
}


def _source_region(box, size, transform):
    # EXIF transforms are orthogonal, so their inverse uses the transpose.
    a, b, c, d, e, f = transform
    left, top, right, bottom = box
    width, height = size
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise OCRFailure("ocr_invalid_output")
    points = [(left / width - e, top / height - f), (right / width - e, bottom / height - f)]
    xs = [a*x + b*y for x, y in points]
    ys = [c*x + d*y for x, y in points]
    return Region(left=min(xs), top=min(ys), right=max(xs), bottom=max(ys))


def _read(image, number, blocks, ocr, remaining):
    # Pillow applies TIFF orientation on load and removes the tag.
    if image.format == "TIFF":
        width, height = image.tag_v2[256], image.tag_v2[257]
        orientation = image.tag_v2.get(274, 1)
    else:
        width, height = image.size
        image.load()
        orientation = image.getexif().get(274, 1)
    image.load()
    transform = TRANSFORMS.get(orientation)
    geometry = Geometry(width=width, height=height, unit="px", transform=transform,
                        rotation={3: 180, 6: 90, 8: 270}.get(orientation, 0),
                        region=Region(left=0, top=0, right=1, bottom=1))
    loc = Frame(kind="frame", frame=number, geometry=geometry)
    blocks.append(Block(block_id=f"frame-{number}", order=len(blocks)+1,
                        kind="image", location=loc, extraction=NATIVE))
    if transform is None:
        return loc, "unknown_orientation"
    if ocr is None:
        return loc, "ocr_pending"
    pending = []
    try:
        with ImageOps.exif_transpose(image) as upright:
            for text, box, extraction in ocr.words(upright):
                if len(pending) >= remaining:
                    raise OCRFailure("ocr_limit_exceeded")
                region = _source_region(box, upright.size, transform)
                source = Frame(kind="frame", frame=number,
                               geometry=geometry.model_copy(update={"region": region}))
                index = len(pending) + 1
                pending.append(Block(block_id=f"frame-{number}-word-{index}",
                                     order=len(blocks)+index, kind="paragraph",
                                     location=source, extraction=extraction, text=text))
    except OCRFailure as error:
        return loc, error.code
    blocks.extend(pending)
    return loc, "ocr_review_required" if pending else "ocr_no_text"


def parse_image(stored: StoredFile, content: bytes, *, ocr: LocalOCR | None = None) -> ParsedDocument:
    ext = stored.file_type
    if (ext not in FORMATS or stored.mime_type != MIME_TYPES[ext]
            or not stored.file_name.lower().endswith("." + ext)
            or stored.file_size != len(content) or stored.file_hash != sha256(content).hexdigest()):
        raise FileValidationError("Image bytes do not match the stored document.")
    FileValidationService().validate(stored.file_name, content)
    blocks, issues = [], []
    status = "partial"
    words = characters = 0
    try:
        with Image.open(BytesIO(content), formats=[FORMATS[ext]]) as image:
            for number in range(1, MAX_PAGES + 1):
                image.seek(number - 1)
                start = len(blocks)
                loc, code = _read(image, number, blocks, ocr, MAX_WORDS - words)
                words += len(blocks) - start - 1
                characters += sum(len(b.text or "") for b in blocks[start:])
                if code == "ocr_limit_exceeded" or characters > MAX_CHARACTERS:
                    status = "failed"
                    blocks, issues = [], [Issue(code="ocr_limit_exceeded", severity="error")]
                    break
                issues.append(Issue(code=code, severity="review", location=loc))
                if image.format != "TIFF" or not image.tag_v2.next:
                    break
    except (OSError, ValueError, TypeError, KeyError, EOFError):
        status = "failed"
        blocks, issues = [], [Issue(code="image_extraction_failed", severity="error")]
    return ParsedDocument(document_id=stored.document_id, document_category=stored.document_category,
                          file_hash=stored.file_hash, file_type=ext, parser=NATIVE.engine,
                          parser_version=NATIVE.version, config_version="image-ocr-v1" if ocr else "image-v1",
                          blocks=tuple(blocks), issues=tuple(issues), status=status)
