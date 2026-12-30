import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.schemas.parsing import Block, ParsedDocument

pytestmark = pytest.mark.unit
BASE = dict(document_id=uuid4(), document_category="rfp", file_hash="a" * 64,
            parser="fixture", parser_version="1", config_version="1", status="complete")
NATIVE = dict(method="native", engine="fixture", version="1")
PAGE = dict(kind="page", page=1)
TEXT = dict(block_id="b1", order=1, kind="paragraph", extraction=NATIVE,
            text="A\U0001f600 100 TB", location=PAGE)
SHEET = dict(kind="sheet", sheet="Sheet1", address="C7:D7")
CELL = dict(row=1, column=1, text="100 TB usable", location=SHEET, column_span=2)
TABLE = dict(block_id="t", order=1, kind="table", extraction=NATIVE, location=SHEET, cells=(CELL,))
ISSUE = dict(code="ocr_pending", severity="review", location=PAGE)


def parse(fmt="pdf", block=TEXT, **changes):
    return ParsedDocument(**(BASE | dict(file_type=fmt, blocks=(block,)) | changes))


@pytest.mark.parametrize("fmt,loc", [
    ("pdf", PAGE), ("docx", dict(kind="word", section=1, paragraph=2)),
    ("pptx", dict(kind="slide", slide=2, shape_id=5)), ("xlsx", SHEET),
    ("txt", dict(kind="lines", first=2, last=3)),
    ("csv", dict(kind="csv", record=1, first=1, last=2)),
    *((ext, dict(kind="frame", frame=n)) for ext, n in
      [("png", 1), ("jpg", 1), ("jpeg", 1), ("tif", 2), ("tiff", 3)]),
])
def test_round_trip(fmt, loc):
    doc = parse(fmt, TEXT | dict(location=loc))
    assert ParsedDocument.model_validate_json(doc.model_dump_json()) == doc
    ref = doc.source_reference("b1", span=(1, 2))
    assert ref["location"]["kind"] == loc["kind"]
    assert ref["span"] == [1, 2]
    assert "100 TB" not in json.dumps(ref)
    with pytest.raises(ValidationError):
        doc.blocks[0].order = 3


def test_cell_locator():
    doc = parse("xlsx", TABLE, document_category="oem")
    ref = doc.source_reference("t", cell=(1, 1), span=(0, 6))
    assert ref["location"]["address"] == "C7:D7"
    assert ref["cell"] == [1, 1]
    assert ref["document_id"] == str(BASE["document_id"])
    assert ref["file_hash"] == BASE["file_hash"]
    with pytest.raises(ValueError):
        doc.source_reference("t", cell=(1, 2))


def test_ocr_geometry():
    geometry = dict(region=dict(left=0, top=0, right=1, bottom=1),
                    width=800, height=400, unit="px", rotation=90)
    doc = parse(block=TEXT | dict(location=PAGE | dict(geometry=geometry),
                extraction=NATIVE | dict(method="ocr", raw_confidence=91, confidence=0.91)))
    ref = doc.source_reference("b1")
    assert ref["location"]["geometry"]["rotation"] == 90
    assert ref["extraction"]["raw_confidence"] == 91


@pytest.mark.parametrize("change", [
    dict(blocks=()), dict(blocks=(TEXT, TEXT | dict(order=2))),
    dict(blocks=(TEXT | dict(order=2),)), dict(file_hash="bad"),
    dict(file_type="docx"), dict(issues=(ISSUE,)), dict(status="partial"),
    dict(status="failed", issues=(ISSUE,)), dict(unknown=True),
    dict(blocks=(TEXT | dict(location=dict(kind="page", page=0)),)),
])
def test_invalid_document(change):
    with pytest.raises(ValidationError):
        parse(**change)


@pytest.mark.parametrize("change", [
    dict(kind="blank"), dict(kind="table"), dict(text=" "), dict(cells=(CELL,)),
    dict(extraction=NATIVE | dict(confidence=1.1)),
    dict(location=dict(kind="lines", first=3, last=2)),
    dict(location=SHEET | dict(address="XFE1")),
    dict(location=SHEET | dict(address="D7:C7")),
])
def test_invalid_block(change):
    with pytest.raises(ValidationError):
        Block(**(TEXT | change))


@pytest.mark.parametrize("cells", [
    (CELL, CELL), (CELL | dict(column_span=100001),),
    (CELL | dict(location=SHEET | dict(sheet="Other")),),
    (CELL | dict(location=SHEET | dict(address="C7")),),
])
def test_invalid_table(cells):
    with pytest.raises(ValidationError):
        parse("xlsx", TABLE | dict(cells=cells))


def test_multiline_csv():
    loc = dict(kind="csv", record=2, first=2, last=3)
    cell = dict(row=1, column=1, text="one\ntwo", location=loc | dict(column=1))
    table = TABLE | dict(location=loc, cells=(cell,))
    doc = parse("csv", table)
    assert doc.source_reference("t", cell=(1, 1))["location"]["last"] == 3
    with pytest.raises(ValidationError):
        parse("csv", table | dict(location=loc | dict(record=3)))


def test_unresolved_review():
    doc = parse(status="partial", issues=(ISSUE,))
    with pytest.raises(ValueError):
        doc.source_reference("b1")
    assert parse(status="failed", blocks=(), issues=(ISSUE | dict(severity="error"),))
    assert parse(issues=(ISSUE | dict(severity="warning"),)).source_reference("b1")


def test_invalid_references():
    with pytest.raises(ValidationError):
        parse("png", TEXT | dict(location=dict(kind="frame", frame=2)))
    with pytest.raises(ValueError):
        parse().source_reference("missing")
    for span in [(-1, 1), (1, 1), (0, 100)]:
        with pytest.raises(ValueError):
            parse().source_reference("b1", span=span)


def test_blank_page_is_not_evidence():
    doc = parse(block=TEXT | dict(kind="blank", text=None))
    with pytest.raises(ValueError):
        doc.source_reference("b1")


def test_integral_offsets_only():
    with pytest.raises(ValueError):
        parse().source_reference("b1", span=(0.5, 2))
    with pytest.raises(ValueError):
        parse("xlsx", TABLE).source_reference("t", cell=(True, 1))
