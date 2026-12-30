"""Sparse XLSX extraction with exact source values and no formula execution."""

from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import openpyxl
from lxml import etree
from openpyxl.cell.read_only import ReadOnlyCell
from openpyxl.utils.cell import get_column_letter, range_boundaries

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import Block, Cell, Extraction, Issue, ParsedDocument, Sheet
from backend.services.file_validation_service import FileValidationService

MAX_SHEETS = 100
MAX_CELLS = 100000
MAX_CHARACTERS = 2000000
MAX_SHEET_BYTES = 32 * 1024 * 1024
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NATIVE = Extraction(method="native", engine="openpyxl", version=openpyxl.__version__)


class _Limit(Exception):
    pass


def _address(row, column):
    return f"{get_column_letter(column)}{row}"


def _value(node, sheet, row, col):
    kind = node.get("t", "n")
    value = node.findtext(NS + "v")
    formula = node.find(NS + "f")
    style = int(node.get("s", "0"))
    if style < 0:
        raise ValueError
    fmt = ReadOnlyCell(sheet, row, col, None, style_id=style).number_format
    if kind == "inlineStr":
        value = "".join(t.text or "" for t in node.findall(f"{NS}is/{NS}t"))
        value += "".join(t.text or "" for t in node.findall(f"{NS}is/{NS}r/{NS}t"))
    elif kind == "s":
        index = int(value)
        if index < 0:
            raise ValueError
        value = sheet._shared_strings[index]
    if formula is not None:
        expression = "=" + formula.text if formula.text else None
        return dict(value_type="formula", text=expression or "", formula=expression,
                    cached_value=value or None, number_format=fmt)
    types = {"n": "number", "d": "date", "b": "boolean", "e": "error",
             "s": "text", "inlineStr": "text", "str": "text"}
    return dict(text=value or "", value_type=types[kind], number_format=fmt)


def _read_sheet(sheet, archive, budget, issues):
    # ReadOnlyWorksheet exposes package paths and shared strings in openpyxl 3.1.5.
    # Stream XML to retain raw numeric lexemes, formula caches and merged ranges.
    path = sheet._worksheet_path
    if archive.getinfo(path).file_size > MAX_SHEET_BYTES:
        raise _Limit
    values, merges = {}, {}
    hidden_rows, hidden_columns = set(), set()
    hidden = sheet.sheet_state != "visible"
    flags = set()
    if hidden:
        flags.add("hidden_sheet")
    with archive.open(path) as source:
        for _, node in etree.iterparse(source, events=("end",), resolve_entities=False,
                                       load_dtd=False, no_network=True):
            if node.tag == NS + "col" and node.get("hidden") in ("1", "true"):
                start, end = int(node.get("min")), int(node.get("max"))
                if not 1 <= start <= end <= 16384:
                    raise ValueError
                hidden_columns.update(range(start, end + 1))
            elif node.tag == NS + "row":
                row = int(node.get("r"))
                if node.get("hidden") in ("1", "true"):
                    hidden_rows.add(row)
                for cell in node.iterchildren(NS + "c"):
                    budget["cells"] -= 1
                    if budget["cells"] < 0:
                        raise _Limit
                    col, r, right, bottom = range_boundaries(cell.get("r"))
                    if (r != row or col != right or bottom != r or (r, col) in values
                            or not 1 <= col <= 16384 or not 1 <= r <= 1048576):
                        raise ValueError
                    value = _value(cell, sheet, r, col)
                    budget["chars"] -= len(value["text"]) + len(value.get("cached_value") or "")
                    if budget["chars"] < 0:
                        raise _Limit
                    values[r, col] = value
                node.clear()
                while node.getprevious() is not None:
                    del node.getparent()[0]
            elif node.tag == NS + "mergeCell":
                x, y, right, bottom = range_boundaries(node.get("ref"))
                if not (1 <= x <= right <= 16384 and 1 <= y <= bottom <= 1048576):
                    raise ValueError
                budget["merged"] -= (right - x + 1) * (bottom - y + 1)
                if budget["merged"] < 0:
                    raise _Limit
                if (y, x) in merges:
                    raise ValueError
                merges[y, x] = (bottom, right)
            elif node.tag in (NS + "drawing", NS + "legacyDrawing", NS + "oleObjects"):
                flags.add("embedded_visual")
    covered = set()
    for (y, x), (bottom, right) in merges.items():
        for r in range(y, bottom + 1):
            for c in range(x, right + 1):
                if (r, c) in covered or ((r, c) != (y, x) and values.get((r, c), {}).get("text")):
                    raise ValueError
                covered.add((r, c))
        values.setdefault((y, x), dict(text="", value_type="blank"))
    cells = []
    max_row = max_col = 1
    for (row, col), data in sorted(values.items()):
        if not data["text"] and (row, col) not in merges and data["value_type"] != "formula":
            continue
        bottom, right = merges.get((row, col), (row, col))
        address = _address(row, col)
        if (row, col) in merges:
            address += ":" + _address(bottom, right)
        row_hidden = any(r in hidden_rows for r in range(row, bottom + 1))
        col_hidden = any(c in hidden_columns for c in range(col, right + 1))
        loc = Sheet(kind="sheet", sheet=sheet.title, address=address,
                    hidden=hidden or row_hidden or col_hidden,
                    row_hidden=row_hidden, column_hidden=col_hidden)
        if row_hidden or col_hidden:
            flags.add("hidden_cells")
        if data["value_type"] in ("formula", "error"):
            issues.append(Issue(code="formula_review" if data["value_type"] == "formula"
                                else "cell_error", severity="review", location=loc))
        cells.append(Cell(row=row, column=col, row_span=bottom-row+1, column_span=right-col+1,
                          location=loc, **data))
        max_row, max_col = max(max_row, bottom), max(max_col, right)
    loc = Sheet(kind="sheet", sheet=sheet.title, address="A1:" + _address(max_row, max_col),
                hidden=hidden)
    for flag in sorted(flags):
        issues.append(Issue(code=flag, severity="review", location=loc))
    if not cells:
        issues.append(Issue(code="empty_sheet", severity="warning", location=loc))
    return loc, tuple(cells)


def _extract(content):
    book = openpyxl.load_workbook(BytesIO(content), read_only=True, keep_links=False)
    blocks, issues = [], []
    budget = dict(cells=MAX_CELLS, merged=MAX_CELLS, chars=MAX_CHARACTERS)
    try:
        if len(book.sheetnames) > MAX_SHEETS:
            raise _Limit
        if len(book.sheetnames) != len(book.worksheets):
            issues.append(Issue(code="unsupported_sheet", severity="review"))
        with ZipFile(BytesIO(content)) as archive:
            for index, sheet in enumerate(book.worksheets, 1):
                location, cells = _read_sheet(sheet, archive, budget, issues)
                blocks.append(Block(block_id=f"sheet-{index}", order=index, location=location,
                                    extraction=NATIVE, kind="table" if cells else "blank", cells=cells))
    finally:
        book.close()
    if not any(c.text.strip() for block in blocks for c in block.cells):
        issues.append(Issue(code="no_extractable_content", severity="review"))
    return tuple(blocks), tuple(issues)


def parse_xlsx(stored: StoredFile, content: bytes) -> ParsedDocument:
    """Verify stored identity and extract worksheets in workbook order."""
    if (stored.file_type != "xlsx" or stored.mime_type != MIME_TYPES["xlsx"]
            or not stored.file_name.lower().endswith(".xlsx")
            or stored.file_size != len(content) or stored.file_hash != sha256(content).hexdigest()):
        raise FileValidationError("XLSX bytes do not match the stored document.")
    FileValidationService().validate(stored.file_name, content)
    try:
        blocks, issues = _extract(content)
        status = "partial" if any(i.severity != "warning" for i in issues) else "complete"
    except (_Limit, ValueError, KeyError, TypeError, IndexError, etree.XMLSyntaxError) as exc:
        code = "xlsx_limit_exceeded" if isinstance(exc, _Limit) else "xlsx_extraction_failed"
        blocks, issues, status = (), (Issue(code=code, severity="error"),), "failed"
    return ParsedDocument(
        document_id=stored.document_id, document_category=stored.document_category,
        file_hash=stored.file_hash, file_type="xlsx", parser=NATIVE.engine,
        parser_version=NATIVE.version, config_version="xlsx-native-v1",
        blocks=blocks, issues=issues, status=status,
    )
