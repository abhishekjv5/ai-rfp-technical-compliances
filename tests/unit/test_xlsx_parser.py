from hashlib import sha256
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services import xlsx_parser

pytestmark = pytest.mark.unit


def save(book, category="rfp", edit=None):
    stream = BytesIO()
    book.save(stream)
    data = stream.getvalue()
    if edit:
        output = BytesIO()
        with ZipFile(stream) as source, ZipFile(output, "w") as target:
            for name in source.namelist():
                raw = source.read(name)
                target.writestr(name, edit(raw) if name.endswith("/sheet1.xml") else raw)
        data = output.getvalue()
    return stored_bytes(data, category)


def stored_bytes(data, category):
    meta = StoredFile(file_name="sample.XLSX", file_type="xlsx", mime_type=MIME_TYPES["xlsx"],
                      file_size=len(data), file_hash=sha256(data).hexdigest(), document_id=uuid4(),
                      document_category=category, owner_id=uuid4(), file_path="internal/sample.xlsx")
    return meta, data


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_order_and_evidence(category):
    book = Workbook()
    sheet = book.active
    sheet.title = "Capacity"
    sheet["C7"] = " 100 TB usable "
    sheet.merge_cells("C7:D8")
    sheet["A9"] = "001"
    sheet["B9"] = 12.5
    sheet["B9"].number_format = '0.00 "TB"'
    book.create_sheet("Blank")
    book.create_sheet("Network")["XFD1048576"] = "10 Gbps"
    args = save(book, category)
    doc = xlsx_parser.parse_xlsx(*args)
    assert doc.status == "complete"
    assert doc == xlsx_parser.parse_xlsx(*args)
    assert ParsedDocument.model_validate_json(doc.model_dump_json()) == doc
    assert [b.location.sheet for b in doc.blocks] == ["Capacity", "Blank", "Network"]
    assert doc.blocks[1].kind == "blank"
    assert len(doc.blocks[2].cells) == 1
    a, b, c = doc.blocks[0].cells
    assert (a.row_span, a.column_span, a.text) == (2, 2, " 100 TB usable ")
    assert b.text == "001"
    assert c.text == "12.5" and c.number_format == '0.00 "TB"'
    ref = doc.source_reference("sheet-1", cell=(7, 3), span=(1, 7))
    assert ref["location"]["address"] == "C7:D8"
    assert ref["document_category"] == category
    assert ref["file_hash"] == args[0].file_hash
    with pytest.raises(ValueError):
        doc.source_reference("sheet-1", cell=(8, 4))


@pytest.mark.parametrize("cached", [None, "999"])
def test_formula_is_never_evaluated(cached):
    book = Workbook()
    book.active["B2"] = "=2+2"
    def inject(raw):
        return raw.replace(b"<v></v>", b"<v>999</v>") if cached else raw
    doc = xlsx_parser.parse_xlsx(*save(book, edit=inject))
    cell, = doc.blocks[0].cells
    assert cell.formula == cell.text == "=2+2"
    assert cell.cached_value == cached
    assert doc.status == "partial"
    assert doc.issues[0].code == "formula_review"
    with pytest.raises(ValueError):
        doc.source_reference("sheet-1", cell=(2, 2))


@pytest.mark.parametrize("state", ["hidden", "veryHidden"])
def test_visibility(state):
    book = Workbook()
    sheet = book.active
    sheet["A1"] = "Merged"
    sheet.merge_cells("A1:B2")
    sheet.row_dimensions[2].hidden = True
    sheet.column_dimensions["B"].hidden = True
    other = book.create_sheet("Other")
    other["A1"] = "private"
    other.sheet_state = state
    doc = xlsx_parser.parse_xlsx(*save(book))
    loc = doc.blocks[0].cells[0].location
    assert loc.hidden and loc.row_hidden and loc.column_hidden
    assert doc.blocks[1].location.hidden and doc.blocks[1].cells[0].location.hidden
    assert {i.code for i in doc.issues} == {"hidden_sheet", "hidden_cells"}
    assert doc.status == "partial"


def test_empty():
    doc = xlsx_parser.parse_xlsx(*save(Workbook()))
    assert doc.status == "partial"
    assert doc.blocks[0].kind == "blank"


def test_error_and_boolean():
    book = Workbook()
    book.active.append([True, "#DIV/0!", 0])
    doc = xlsx_parser.parse_xlsx(*save(book))
    assert [c.value_type for c in doc.blocks[0].cells] == ["boolean", "error", "number"]
    assert doc.blocks[0].cells[-1].text == "0"
    assert doc.issues[0].code == "cell_error"


@pytest.mark.parametrize("limit", ["MAX_CELLS", "MAX_SHEET_BYTES", "MAX_CHARACTERS", "MAX_SHEETS"])
def test_limits(monkeypatch, limit):
    book = Workbook()
    book.active.append(["Capacity", "100 TB"])
    book.create_sheet()
    monkeypatch.setattr(xlsx_parser, limit, 1)
    doc = xlsx_parser.parse_xlsx(*save(book))
    assert doc.status == "failed" and not doc.blocks
    assert doc.issues[0].code == "xlsx_limit_exceeded"


def test_large_merge(monkeypatch):
    book = Workbook()
    book.active.merge_cells("A1:C3")
    monkeypatch.setattr(xlsx_parser, "MAX_CELLS", 4)
    doc = xlsx_parser.parse_xlsx(*save(book))
    assert doc.status == "failed"


def test_inconsistent_address():
    book = Workbook()
    book.active["A1"] = "data"
    args = save(book, edit=lambda raw: raw.replace(b'r="A1"', b'r="A2"'))
    doc = xlsx_parser.parse_xlsx(*args)
    assert doc.status == "failed" and doc.issues[0].code == "xlsx_extraction_failed"


def test_integrity():
    meta, data = save(Workbook())
    for bad in (data[:-1], b"!" + data[1:]):
        with pytest.raises(FileValidationError):
            xlsx_parser.parse_xlsx(meta, bad)


def test_shared_strings_and_cached_value():
    import xlsxwriter

    stream = BytesIO()
    with xlsxwriter.Workbook(stream, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Hardware")
        sheet.write_string("A1", "00124")
        sheet.write_string("B1", "100 TB usable")
        sheet.write_formula("C1", "=2+2", None, 4)
    doc = xlsx_parser.parse_xlsx(*stored_bytes(stream.getvalue(), "oem"))
    a, b, c = doc.blocks[0].cells
    assert (a.text, b.text) == ("00124", "100 TB usable")
    assert c.formula == "=2+2" and c.cached_value == "4"
    assert doc.status == "partial"


def test_preserve_numeric_lexeme():
    book = Workbook()
    book.active["A1"] = 123
    args = save(book, edit=lambda raw: raw.replace(b"<v>123</v>", b"<v>123.00000000000001</v>"))
    doc = xlsx_parser.parse_xlsx(*args)
    assert doc.blocks[0].cells[0].text == "123.00000000000001"


def test_overlapping_ranges():
    book = Workbook()
    book.active.merge_cells("A1:B2")
    def overlap(raw):
        return raw.replace(b"</mergeCells>", b'<mergeCell ref="B2:C3"/></mergeCells>')
    doc = xlsx_parser.parse_xlsx(*save(book, edit=overlap))
    assert doc.status == "failed" and not doc.blocks
