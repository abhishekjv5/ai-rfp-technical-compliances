from io import BytesIO
from uuid import uuid4

import pymupdf
import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation

from backend.core.exceptions import FileValidationError, ResourceNotFoundError
from backend.core.file_formats import UPLOAD_TYPES
from backend.services.document_parsing_service import READERS, DocumentParsingService, parse_document
from backend.services.file_storage_service import FileStorageService
from backend.services.file_validation_service import FileValidationService
from backend.services.image_parser import FORMATS

pytestmark = pytest.mark.unit


def content_for(ext):
    stream = BytesIO()
    if ext == "txt":
        return b"Capacity"
    if ext == "csv":
        return b"Capacity,100"
    if ext == "pdf":
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), "Capacity")
            return doc.tobytes()
    if ext in FORMATS:
        Image.new("RGB", (20, 20), "white").save(stream, FORMATS[ext])
        return stream.getvalue()
    if ext == "docx":
        doc = Document()
        doc.add_paragraph("Capacity")
    elif ext == "xlsx":
        doc = Workbook()
        doc.active["A1"] = "Capacity"
    elif ext == "pptx":
        doc = Presentation()
        doc.slides.add_slide(doc.slide_layouts[5]).shapes.title.text = "Capacity"
    else:
        pytest.fail("Missing format fixture")
    doc.save(stream)
    return stream.getvalue()


def save(storage, ext, category):
    content = content_for(ext)
    validated = FileValidationService().validate("scan." + ext, content)
    return storage.save_file(validated, content, category, uuid4())


@pytest.mark.parametrize("ext", sorted(UPLOAD_TYPES))
@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_storage_to_parser(tmp_path, ext, category):
    assert set(READERS) == UPLOAD_TYPES
    storage = FileStorageService(upload_dir=tmp_path)
    stored = save(storage, ext, category)
    before = storage.read_file(stored.file_path)
    result = DocumentParsingService(storage).parse(stored)
    assert result.document_id == stored.document_id and result.document_category == category
    assert result.file_type == ext and result.file_hash == stored.file_hash
    assert result.status == ("partial" if ext in FORMATS else "complete")
    assert result.blocks
    assert storage.read_file(stored.file_path) == before


@pytest.mark.parametrize("replacement", [b"short", b"Capacity!", b"capacity"])
def test_changed_content(tmp_path, replacement):
    storage = FileStorageService(upload_dir=tmp_path)
    stored = save(storage, "txt", "rfp")
    (tmp_path / stored.file_path).write_bytes(replacement)
    with pytest.raises(FileValidationError):
        DocumentParsingService(storage).parse(stored)


def test_mismatched_identity_and_missing_source(tmp_path):
    storage = FileStorageService(upload_dir=tmp_path)
    stored = save(storage, "txt", "oem")
    service = DocumentParsingService(storage)
    storage.delete_file(stored.file_path)
    for update in ({"owner_id": uuid4()}, {"document_id": uuid4()},
                   {"document_category": "rfp"}, {"file_size": 10**12}):
        with pytest.raises(FileValidationError):
            service.parse(stored.model_copy(update=update))
    with pytest.raises(ResourceNotFoundError):
        service.parse(stored)
    with pytest.raises(FileValidationError):
        parse_document(stored.model_copy(update={"file_type": "unknown"}), b"Capacity")
