"""Native PowerPoint extraction in slide and shape tree order."""

from hashlib import sha256
from io import BytesIO

import pptx
from lxml.etree import XMLSyntaxError
from pptx.enum.shapes import MSO_SHAPE_TYPE

from backend.ai.contracts import Region
from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import Block, Cell, Extraction, Geometry, Issue, ParsedDocument, Slide
from backend.services.file_validation_service import FileValidationService

MAX_SLIDES = 500
MAX_SHAPES = 20000
MAX_BLOCKS = 20000
MAX_CELLS = 100000
MAX_CHARACTERS = 2000000
NATIVE = Extraction(method="native", engine="python-pptx", version=pptx.__version__)


class _Limit(Exception):
    pass


def _geometry(deck, shape):
    w, h = deck.slide_width, deck.slide_height
    x, y, dx, dy = shape.left, shape.top, shape.width, shape.height
    if None in (w, h, x, y, dx, dy) or shape.rotation:
        return None
    if not (0 <= x < x + dx <= w and 0 <= y < y + dy <= h):
        return None
    region = Region(left=x/w, top=y/h, right=(x+dx)/w, bottom=(y+dy)/h)
    return Geometry(region=region, width=w, height=h, unit="emu")


def _shape_tree(shapes):
    """Visit descendants in display-tree order without recursive Python calls."""
    stack = [iter(shapes)]
    while stack:
        shape = next(stack[-1], None)
        if shape is None:
            stack.pop()
            continue
        yield shape, len(stack) > 1
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            stack.append(iter(shape.shapes))


def _extract(deck):
    if len(deck.slides) > MAX_SLIDES:
        raise _Limit
    blocks, issues = [], []
    characters = shapes = area = 0

    def review(code, location):
        issues.append(Issue(code=code, severity="review", location=location))

    def emit(kind, location, text=None, cells=()):
        nonlocal characters
        characters += len(text or "") + sum(len(c.text) for c in cells)
        order = len(blocks) + 1
        if order > MAX_BLOCKS or characters > MAX_CHARACTERS:
            raise _Limit
        blocks.append(Block(block_id=f"pptx-{order}", order=order, kind=kind,
                            location=location, extraction=NATIVE, text=text, cells=cells))

    def paragraphs(frame, loc, kind):
        for index, paragraph in enumerate(frame.paragraphs, 1):
            text = paragraph.text
            if text.strip():
                emit(kind, loc.model_copy(update={"paragraph": index}), text)

    for number, slide in enumerate(deck.slides, 1):
        base = Slide(kind="slide", slide=number)
        start = len(blocks)
        if slide._element.get("show") in ("0", "false"):
            review("hidden_slide", base)
        title = slide.shapes.title
        for shape, grouped in _shape_tree(slide.shapes):
            shapes += 1
            if shapes > MAX_SHAPES:
                raise _Limit
            loc = Slide(kind="slide", slide=number, shape_id=shape.shape_id,
                        geometry=None if grouped else _geometry(deck, shape))
            if shape.element.xpath("./*/p:cNvPr[@hidden='1' or @hidden='true']"):
                review("hidden_shape", loc)
            if loc.geometry is None and not grouped:
                review("unresolved_geometry", loc)
            if shape.has_table:
                table = shape.table
                area += len(table.rows) * len(table.columns)
                if area > MAX_CELLS:
                    raise _Limit
                cells = tuple(
                    Cell(row=r, column=c, row_span=cell.span_height, column_span=cell.span_width,
                         text=cell.text, location=loc, header=bool(table.first_row and r == 1))
                    for r, row in enumerate(table.rows, 1)
                    for c, cell in enumerate(row.cells, 1) if not cell.is_spanned
                )
                emit("table", loc, cells=cells)
            elif shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                emit("diagram", loc)
                review("embedded_visual", loc)
                review("group_layout_review", loc)
            elif shape.has_text_frame:
                heading = title is not None and title.shape_id == shape.shape_id
                paragraphs(shape.text_frame, loc, "heading" if heading else "paragraph")
                if not shape.is_placeholder and not shape.text.strip():
                    review("empty_or_visual_shape", loc)
            else:
                picture = shape.shape_type == MSO_SHAPE_TYPE.PICTURE
                emit("image" if picture else "diagram", loc)
                review("embedded_visual", loc)
        if len(blocks) == start:
            review("no_slide_content", base)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_placeholder
            if notes is not None:
                loc = Slide(kind="slide", slide=number, shape_id=notes.shape_id, notes=True)
                paragraphs(notes.text_frame, loc, "paragraph")
    if not blocks and not issues:
        review("no_extractable_content", None)
    return tuple(blocks), tuple(issues)


def parse_pptx(stored: StoredFile, content: bytes) -> ParsedDocument:
    """Validate stored identity, then extract from memory without updating the file."""
    if (stored.file_type != "pptx" or stored.mime_type != MIME_TYPES["pptx"]
            or not stored.file_name.lower().endswith(".pptx")
            or stored.file_size != len(content) or stored.file_hash != sha256(content).hexdigest()):
        raise FileValidationError("PPTX bytes do not match the stored document.")
    FileValidationService().validate(stored.file_name, content)
    try:
        blocks, issues = _extract(pptx.Presentation(BytesIO(content)))
        status = "partial" if issues else "complete"
    except (_Limit, ValueError, KeyError, IndexError, AttributeError, TypeError, RuntimeError, XMLSyntaxError) as exc:
        code = "pptx_limit_exceeded" if isinstance(exc, _Limit) else "pptx_extraction_failed"
        blocks, issues = (), (Issue(code=code, severity="error"),)
        status = "failed"
    return ParsedDocument(
        document_id=stored.document_id, document_category=stored.document_category,
        file_hash=stored.file_hash, file_type="pptx", parser=NATIVE.engine,
        parser_version=NATIVE.version, config_version="pptx-native-v2",
        blocks=blocks, issues=issues, status=status,
    )

