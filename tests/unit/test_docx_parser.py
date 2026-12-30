from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from docx.oxml import OxmlElement
from PIL import Image

from backend.core.exceptions import FileValidationError
from backend.core.file_formats import MIME_TYPES
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services import docx_parser

pytestmark = pytest.mark.unit


def save(doc, category="rfp"):
    stream = BytesIO()
    doc.save(stream)
    data = stream.getvalue()
    meta = StoredFile(file_name="RFP.DOCX", file_type="docx", mime_type=MIME_TYPES["docx"],
                      document_category=category, document_id=uuid4(), owner_id=uuid4(),
                      file_hash=sha256(data).hexdigest(), file_size=len(data), file_path="private")
    return meta, data


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_order_hierarchy_and_merged_grid(category):
    doc = Document()
    doc.add_heading("Storage", 1)
    doc.add_heading("Capacity", 2)
    doc.add_paragraph("  Keep units  ")
    table = doc.add_table(3, 3)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    table.cell(0, 0).merge(table.cell(1, 1)).text = "100 TB usable"
    table.cell(2, 2).text = "001"
    doc.add_heading("Network", 1)
    doc.add_paragraph("10 Gbps")
    args = save(doc, category)
    result = docx_parser.parse_docx(*args)
    assert result.status == "complete"
    assert result == docx_parser.parse_docx(*args)
    assert ParsedDocument.model_validate_json(result.model_dump_json()) == result
    assert [b.kind for b in result.blocks] == [
        "heading", "heading", "paragraph", "table", "heading", "paragraph",
    ]
    assert result.blocks[2].text == "  Keep units  "
    assert result.blocks[-1].location.headings == ("Network",)
    block = result.blocks[3]
    assert block.location.headings == ("Storage", "Capacity")
    assert len(block.cells) == 6
    anchor = block.cells[0]
    assert anchor.header and anchor.text == "100 TB usable"
    assert (anchor.row_span, anchor.column_span) == (2, 2)
    assert block.cells[-1].text == "001"
    ref = result.source_reference(block.block_id, cell=(1, 1), span=(0, 6))
    assert ref["location"]["table"] == 1 and ref["location"]["section"] == 1
    assert ref["document_category"] == category
    assert "page" not in ref["location"]
    with pytest.raises(ValueError):
        result.source_reference(block.block_id, cell=(2, 2))


def test_sections_and_header_variants():
    doc = Document()
    section = doc.sections[0]
    section.different_first_page_header_footer = True
    doc.settings.odd_and_even_pages_header_footer = True
    section.header.paragraphs[0].text = "Shared"
    section.first_page_header.paragraphs[0].text = "First"
    section.even_page_footer.paragraphs[0].text = "Even"
    doc.add_heading("Specs", 1)
    second = doc.add_section()
    second.footer.is_linked_to_previous = False
    second.footer.paragraphs[0].text = "Footer"
    doc.add_paragraph("Details")
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "complete"
    assert [b.text for b in result.blocks].count("Shared") == 1
    locations = {b.text: b.location for b in result.blocks}
    assert locations["Shared"].part == "header"
    assert locations["First"].variant == "first"
    assert locations["Even"].variant == "even"
    assert locations["Footer"].section == 2
    assert locations["Footer"].part == "footer"
    assert locations["Footer"].headings == ()
    assert locations["Details"].section == 2
    assert locations["Details"].headings == ("Specs",)


@pytest.mark.parametrize("inside_table", [False, True])
def test_embedded_image(inside_table):
    doc = Document()
    p = doc.add_table(1, 1).cell(0, 0).paragraphs[0] if inside_table else doc.add_paragraph()
    image = BytesIO()
    Image.new("RGB", (10, 10)).save(image, "PNG")
    p.add_run("Diagram").add_picture(image)
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "partial"
    assert result.blocks[-1].kind == "image"
    assert result.issues[0].code == "embedded_visual"
    with pytest.raises(ValueError):
        result.source_reference("word-1")


@pytest.mark.parametrize("case,code", [
    ("empty", "no_extractable_content"), ("nested", "nested_table"),
    ("hidden", "dynamic_or_hidden_content"), ("long", "heading_path_truncated"),
    ("revision", "unsupported_word_content"),
])
def test_review(case, code):
    doc = Document()
    if case == "nested":
        doc.add_table(1, 1).cell(0, 0).add_table(1, 1)
    if case == "hidden":
        doc.add_paragraph().add_run("hidden").font.hidden = True
    if case == "long":
        doc.add_heading("A" * 300, 1)
    if case == "revision":
        doc.add_paragraph("before")._p.append(OxmlElement("w:ins"))
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "partial"
    assert code in {i.code for i in result.issues}


@pytest.mark.parametrize("limit", ["MAX_BLOCKS", "MAX_CHARACTERS", "MAX_CELLS", "MAX_SECTIONS"])
def test_limits(monkeypatch, limit):
    doc = Document()
    doc.add_paragraph("Capacity")
    doc.add_table(2, 2)
    doc.add_section()
    monkeypatch.setattr(docx_parser, limit, 1)
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "failed" and not result.blocks
    assert result.issues[0].code == "docx_limit_exceeded"


def test_identity():
    meta, data = save(Document())
    for bad in (data[:-1], b"!" + data[1:]):
        with pytest.raises(FileValidationError):
            docx_parser.parse_docx(meta, bad)


def test_orphan_vertical_merge():
    doc = Document()
    doc.add_paragraph("Earlier text")
    tc = doc.add_table(1, 1).cell(0, 0)._tc
    tc.get_or_add_tcPr().append(OxmlElement("w:vMerge"))
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "failed" and not result.blocks
    assert result.issues[0].code == "docx_extraction_failed"


def test_empty_table():
    doc = Document()
    doc.add_table(0, 2)
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "partial"
    assert result.issues[0].code == "empty_table"


@pytest.mark.parametrize("part", ["first_page_header", "even_page_footer"])
def test_inactive_part(part):
    doc = Document()
    doc.add_paragraph("Active content")
    getattr(doc.sections[0], part).paragraphs[0].text = "Old version"
    result = docx_parser.parse_docx(*save(doc))
    assert result.status == "partial"
    assert result.issues[0].code == "inactive_word_part"
