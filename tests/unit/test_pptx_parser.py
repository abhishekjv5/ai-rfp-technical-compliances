from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pytest
from pptx import Presentation

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services import pptx_parser

pytestmark = pytest.mark.unit


def save(doc, category="rfp"):
    stream = BytesIO()
    doc.save(stream)
    data = stream.getvalue()
    meta = StoredFile(file_name="RFP.PPTX", file_type="pptx", mime_type=MIME_TYPES["pptx"],
                      document_category=category, document_id=uuid4(), owner_id=uuid4(),
                      file_hash=sha256(data).hexdigest(), file_size=len(data), file_path="private")
    return meta, data


def deck_with_text():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Storage"
    return deck, slide


def test_order_notes_and_merged_cells():
    deck, slide = deck_with_text()
    table = slide.shapes.add_table(2, 2, 100, 200, 3000000, 1000000).table
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 0).text = "Capacity"
    slide.notes_slide.notes_text_frame.text = "Private\n\nSecond"
    args = save(deck, "oem")
    result = pptx_parser.parse_pptx(*args)
    assert result.status == "complete"
    assert result == pptx_parser.parse_pptx(*args)
    assert result == ParsedDocument.model_validate_json(result.model_dump_json())
    title, grid, first, second = result.blocks
    assert title.kind == "heading" and title.location.geometry.unit == "emu"
    assert not title.location.notes and first.location.notes
    assert second.location.paragraph == 3 and second.text == "Second"
    assert len(grid.cells) == 3 and grid.cells[0].column_span == 2
    assert result.source_reference(grid.block_id, cell=(1, 1))["cell"] == [1, 1]


def test_group_requires_review():
    deck, slide = deck_with_text()
    slide.shapes.add_group_shape()
    result = pptx_parser.parse_pptx(*save(deck))
    assert result.status == "partial"
    assert result.blocks[-1].kind == "diagram"
    assert any(issue.code == "embedded_visual" for issue in result.issues)


def test_identity_and_limit(monkeypatch):
    deck, slide = deck_with_text()
    slide.notes_slide.notes_text_frame.text = "More"
    meta, data = save(deck)
    with pytest.raises(FileValidationError):
        pptx_parser.parse_pptx(meta, data[:-1])
    monkeypatch.setattr(pptx_parser, "MAX_BLOCKS", 1)
    result = pptx_parser.parse_pptx(meta, data)
    assert result.status == "failed" and not result.blocks
    assert result.issues[0].code == "pptx_limit_exceeded"


def test_nested_group_content_and_locations():
    deck, slide = deck_with_text()
    group = slide.shapes.add_group_shape()
    child = group.shapes.add_textbox(100, 200, 900000, 500000)
    child.text = "Capacity\n100 TB"
    nested = group.shapes.add_group_shape()
    label = nested.shapes.add_textbox(900000, 600000, 900000, 300000)
    label.text = "Usable"
    slide.shapes.add_textbox(100, 200, 900000, 500000).text = "Outside"
    args = save(deck, "oem")
    result = pptx_parser.parse_pptx(*args)
    assert result.status == "partial"
    assert result == pptx_parser.parse_pptx(*args)
    assert [b.text for b in result.blocks] == [
        "Storage", None, "Capacity", "100 TB", None, "Usable", "Outside",
    ]
    assert result.blocks[3].location.paragraph == 2
    assert result.blocks[3].location.shape_id == child.shape_id
    assert result.blocks[5].location.shape_id == label.shape_id
    assert result.blocks[5].location.geometry is None
    assert result.blocks[-1].location.geometry is not None
    assert any(i.code == "group_layout_review" for i in result.issues)
    with pytest.raises(ValueError):
        result.source_reference(result.blocks[3].block_id)


def test_group_children_count_against_limit(monkeypatch):
    deck, slide = deck_with_text()
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(100, 200, 900000, 500000).text = "Child"
    monkeypatch.setattr(pptx_parser, "MAX_SHAPES", 2)
    result = pptx_parser.parse_pptx(*save(deck))
    assert result.status == "failed" and not result.blocks
    assert result.issues[0].code == "pptx_limit_exceeded"


@pytest.mark.parametrize("value", ["1", "true"])
def test_hidden_shape_requires_review(value):
    deck, slide = deck_with_text()
    slide.shapes.title.element.xpath("./*/p:cNvPr")[0].set("hidden", value)
    result = pptx_parser.parse_pptx(*save(deck))
    assert result.status == "partial"
    assert any(i.code == "hidden_shape" for i in result.issues)
