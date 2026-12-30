"""Native DOCX parsing. Locations identify sections and parts, never inferred pages."""

import re
from hashlib import sha256
from io import BytesIO

import docx
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import Block, Cell, Extraction, Issue, ParsedDocument, Word
from backend.services.file_validation_service import FileValidationService

MAX_SECTIONS = 200
MAX_BLOCKS = 20000
MAX_CELLS = 100000
MAX_CHARACTERS = 2000000
NATIVE = Extraction(method="native", engine="python-docx", version=docx.__version__)


class _Limit(Exception):
    pass


def _cells(table: Table, location: Word, remaining: int) -> tuple[tuple[Cell, ...], int]:
    """Follow XML merge anchors directly, without expanding untrusted grid spans."""
    anchors = []
    active = {}
    area = 0
    for row_index, row in enumerate(table.rows, 1):
        column = row.grid_cols_before + 1
        headers = row._tr.xpath("./w:trPr/w:tblHeader")
        header = bool(headers and headers[0].get(qn("w:val")) not in ("0", "false", "off"))
        current = {}
        for tc in row._tr.tc_lst:
            width = tc.grid_span
            area += width
            if area > remaining:
                raise _Limit
            key = (column, width)
            if tc.vMerge == "continue":
                if key not in active or _Cell(tc, table).text.strip():
                    raise ValueError("Invalid vertical merge.")
                anchor = active[key]
                anchor["row_span"] += 1
            else:
                anchor = dict(row=row_index, column=column, row_span=1, column_span=width,
                              text=_Cell(tc, table).text, location=location, header=header)
                anchors.append(anchor)
            if tc.vMerge is not None:
                current[key] = anchor
            column += width
        active = current
    return tuple(Cell(**item) for item in anchors), area


def _parts(section):
    # Linked parts are recorded once at their defining section.
    for part in ("header", "body", "footer"):
        if part == "body":
            yield part, "default", section
            continue
        for variant, prefix in (("default", ""), ("first", "first_page_"), ("even", "even_page_")):
            container = getattr(section, prefix + part)
            if not container.is_linked_to_previous:
                yield part, variant, container


def _extract(document):
    if len(document.sections) > MAX_SECTIONS:
        raise _Limit
    blocks, issues = [], []
    characters = area = 0
    body_headings = {}

    def review(code, location=None):
        issues.append(Issue(code=code, severity="review", location=location))

    def emit(kind, location, text=None, cells=()):
        nonlocal characters
        characters += len(text or "") + sum(len(c.text) for c in cells)
        if characters > MAX_CHARACTERS or len(blocks) >= MAX_BLOCKS:
            raise _Limit
        order = len(blocks) + 1
        blocks.append(Block(block_id=f"word-{order}", order=order, kind=kind,
                            location=location, extraction=NATIVE, text=text, cells=cells))

    if document.element.body.xpath(".//w:ins | .//w:del | .//w:sdt | .//w:altChunk | "
                                   ".//w:footnoteReference | .//w:endnoteReference"):
        review("unsupported_word_content")

    for number, section in enumerate(document.sections, 1):
        for part, variant, container in _parts(section):
            if ((variant == "first" and not section.different_first_page_header_footer)
                    or (variant == "even" and not document.settings.odd_and_even_pages_header_footer)):
                review("inactive_word_part", Word(kind="word", section=number, part=part, variant=variant))
            headings = body_headings if part == "body" else {}
            paragraph = table = 0
            for item in container.iter_inner_content():
                base = dict(kind="word", section=number, part=part, variant=variant)
                if isinstance(item, Paragraph):
                    paragraph += 1
                    text = item.text
                    match = re.fullmatch(r"Heading ([1-9])", item.style.name or "")
                    if match and text.strip():
                        level = int(match[1])
                        for deeper in list(headings):
                            if deeper >= level:
                                del headings[deeper]
                        headings[level] = text.strip()[:255]
                    loc = Word(**base, paragraph=paragraph, headings=tuple(headings.values()))
                    if text.strip():
                        emit("heading" if match else "paragraph", loc, text=text)
                        if match and len(text.strip()) > 255:
                            review("heading_path_truncated", loc)
                else:
                    table += 1
                    loc = Word(**base, table=table, headings=tuple(headings.values()))
                    cells, size = _cells(item, loc, MAX_CELLS - area)
                    area += size
                    if cells:
                        emit("table", loc, cells=cells)
                    else:
                        review("empty_table", loc)
                    if item._element.xpath(".//w:tbl"):
                        review("nested_table", loc)
                if item._element.xpath(".//w:drawing | .//w:pict | .//w:object"):
                    emit("image", loc)
                    review("embedded_visual", loc)
                if item._element.xpath(".//w:fldSimple | .//w:fldChar | .//w:vanish"):
                    review("dynamic_or_hidden_content", loc)
    if not blocks:
        review("no_extractable_content")
    return tuple(blocks), tuple(issues)


def parse_docx(stored: StoredFile, content: bytes) -> ParsedDocument:
    """Validate stored identity, then extract from memory without updating the file."""
    if (stored.file_type != "docx" or stored.mime_type != MIME_TYPES["docx"]
            or not stored.file_name.lower().endswith(".docx")
            or stored.file_size != len(content) or stored.file_hash != sha256(content).hexdigest()):
        raise FileValidationError("DOCX bytes do not match the stored document.")
    FileValidationService().validate(stored.file_name, content)
    try:
        blocks, issues = _extract(docx.Document(BytesIO(content)))
        status = "partial" if issues else "complete"
    except (_Limit, ValueError, KeyError, IndexError, AttributeError, TypeError, RuntimeError) as exc:
        code = "docx_limit_exceeded" if isinstance(exc, _Limit) else "docx_extraction_failed"
        blocks, issues = (), (Issue(code=code, severity="error"),)
        status = "failed"
    return ParsedDocument(
        document_id=stored.document_id, document_category=stored.document_category,
        file_hash=stored.file_hash, file_type="docx", parser=NATIVE.engine,
        parser_version=NATIVE.version, config_version="docx-native-v1",
        blocks=blocks, issues=issues, status=status,
    )
