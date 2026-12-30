from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pymupdf as pdf
import pytest
from PIL import Image, ImageDraw

from backend.core.exceptions import FileValidationError
from backend.schemas.file import StoredFile
from backend.services import pdf_parser

pytestmark = pytest.mark.unit


def make(*pages, rotation=0):
    with pdf.open() as doc:
        for kind in pages:
            page = doc.new_page(width=300, height=500)
            if kind in ("text", "mixed"):
                page.insert_text((20, 250), "Second")
                page.insert_text((20, 40), "100 TB usable")
            if kind in ("scan", "mixed"):
                image = Image.new("RGB", (200, 90), "white")
                ImageDraw.Draw(image).text((4, 8), "Capacity", fill="black")
                data = BytesIO()
                image.save(data, "PNG")
                page.insert_image((20, 100, 220, 190), stream=data.getvalue())
            if kind == "diagram":
                page.draw_rect((30, 60, 90, 120))
            if kind == "hidden":
                page.insert_text((20, 40), "Hidden", render_mode=3)
            if kind == "note":
                page.add_text_annot((20, 40), "Review")
            if kind == "columns":
                page.insert_text((20, 40), "Left")
                page.insert_text((180, 42), "Right")
            page.set_rotation(rotation)
        return doc.tobytes()


def stored(data, category="rfp"):
    return StoredFile(file_name="sample.pdf", file_type="pdf", file_size=len(data),
                      file_hash=sha256(data).hexdigest(), mime_type="application/pdf",
                      document_id=uuid4(), owner_id=uuid4(), document_category=category,
                      file_path="internal/sample.pdf")


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_native_order_and_evidence(category):
    data = make("text", "blank", "text")
    meta = stored(data, category)
    result = pdf_parser.parse_pdf(meta, data)
    assert result == pdf_parser.parse_pdf(meta, data)
    assert result.status == "complete"
    assert [b.location.page for b in result.blocks] == [1, 1, 2, 3, 3]
    assert [b.text for b in result.blocks[:2]] == ["100 TB usable\n", "Second\n"]
    assert result.blocks[2].kind == "blank"
    ref = result.source_reference("p3-b1", span=(0, 6))
    assert ref["location"]["page"] == 3
    assert ref["file_hash"] == meta.file_hash
    assert ref["document_category"] == category
    assert meta.file_path not in result.model_dump_json()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_rotation(rotation):
    data = make("text", rotation=rotation)
    result = pdf_parser.parse_pdf(stored(data), data)
    g = next(b.location.geometry for b in result.blocks if "100 TB" in b.text)
    assert g.rotation == rotation
    assert g.width == (500 if rotation in (90, 270) else 300)
    a, b, c, d, e, f = g.transform
    assert g.region.left <= 21*a + 39*c + e <= g.region.right
    assert g.region.top <= 21*b + 39*d + f <= g.region.bottom


@pytest.mark.parametrize("kind,code", [
    ("scan", "ocr_pending"), ("mixed", "mixed_image_review"),
    ("diagram", "vector_layout_review"), ("hidden", "hidden_text"),
    ("columns", "reading_order_review"), ("note", "annotation_review"),
])
def test_pending(kind, code):
    data = make("text", kind, "blank")
    result = pdf_parser.parse_pdf(stored(data), data)
    assert result.status == "partial"
    assert any(i.code == code and i.location.page == 2 for i in result.issues)
    assert result.blocks[-1].kind == "blank"
    if kind == "mixed":
        assert {b.kind for b in result.blocks if b.location.page == 2} == {"image", "paragraph"}
    with pytest.raises(ValueError):
        result.source_reference("p1-b1")


@pytest.mark.parametrize("name", ["MAX_PAGES", "MAX_BLOCKS", "MAX_CHARACTERS", "MAX_PAGE_OBJECTS"])
def test_limits(monkeypatch, name):
    data = make("blank", "text")
    monkeypatch.setattr(pdf_parser, name, 1)
    result = pdf_parser.parse_pdf(stored(data), data)
    assert result.status == "failed" and not result.blocks
    assert result.issues[0].code == "pdf_limit_exceeded"


def test_identity_and_validation():
    data = make("text")
    for content in (data[:-1], b"x" + data[1:]):
        with pytest.raises(FileValidationError):
            pdf_parser.parse_pdf(stored(data), content)
    with pytest.raises(FileValidationError):
        pdf_parser.parse_pdf(stored(b"bad"), b"bad")


def test_reader_failure(monkeypatch):
    data = make("text")
    def broken(page):
        raise RuntimeError("private diagnostic")
    monkeypatch.setattr(pdf_parser, "_parts", broken)
    result = pdf_parser.parse_pdf(stored(data), data)
    assert result.status == "failed"
    assert result.issues[0].code == "pdf_extraction_failed"
    assert "private" not in result.model_dump_json()


def test_ocr_page_scope():
    class Reader:
        def words(self, image):
            return iter(())

    data = make("mixed", "scan", "mixed")
    result = pdf_parser.parse_pdf(stored(data), data, ocr=Reader(), review_page=2)
    assert result.status == "partial" and result.blocks
    assert {b.location.page for b in result.blocks} == {2}
    assert any(i.code == "page_review_only" for i in result.issues)
