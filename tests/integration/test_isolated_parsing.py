"""Opt-in PostgreSQL and Docker smoke test. All DDL rolls back with the transaction."""

import os
from importlib import import_module
from io import BytesIO
from uuid import uuid4

import pymupdf
import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.orm import sessionmaker

from backend.core.config import settings
from backend.models import OEMDocument, OEMProduct, ParsingJob, Project, RFPDocument
from backend.parsing_worker import isolated_reader
from backend.schemas.oem_document import OEMDocumentUpload
from backend.services.collection_search import search
from backend.services.ocr_review import review_ocr
from backend.services.oem_document_service import OEMDocumentService
from backend.services.parsing_preview import load_preview
from backend.schemas.rfp_document import RFPDocumentUpload
from backend.services.file_storage_service import FileStorageService
from backend.services.parsing_queue import ParsingQueue
from backend.services.rfp_document_service import RFPDocumentService


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("RUN_PARSER_DOCKER_TEST") != "1", reason="Requires local reader image"),
]


@pytest.fixture
def pipeline(test_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "PARSING_AUTO_QUEUE", True)
    migration = import_module("migrations.versions.6bf87c21a902_parsing_jobs")
    with test_engine.connect() as conn:
        txn = conn.begin()
        try:
            schema = "parser_test_" + uuid4().hex
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
            conn.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
            for model in (Project, OEMProduct, RFPDocument, OEMDocument):
                model.__table__.create(conn)
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
            sessions = sessionmaker(conn, join_transaction_mode="create_savepoint")
            storage = FileStorageService(upload_dir=tmp_path)
            yield sessions, storage, ParsingQueue(sessions, storage)
            with Operations.context(MigrationContext.configure(conn)):
                migration.downgrade()
        finally:
            txn.rollback()


def upload(sessions, storage, kind, ext, data):
    owner = uuid4()
    options = dict(session_factory=sessions, file_storage_service=storage)
    with sessions.begin() as session:
        if kind == "rfp":
            session.add(Project(id=owner, name="Demo", customer_name="Customer"))
        else:
            session.add(OEMProduct(id=owner, manufacturer="Demo", model_name="Shelf", category="Storage"))
    fields = dict(file_name=f"sample.{ext}", content=data)
    if kind == "rfp":
        doc = RFPDocumentService(**options).upload_document(RFPDocumentUpload(project_id=owner, **fields))
    else:
        doc = OEMDocumentService(**options).upload_document(OEMDocumentUpload(product_id=owner, **fields))
    return owner, doc


def native_sample(ext):
    stream = BytesIO()
    if ext == "pdf":
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Capacity 500 TB")
            return pdf.tobytes()
    if ext == "txt":
        return b"Capacity\n\n500 TB"
    if ext == "csv":
        return b"Requirement,Value\r\nCapacity,500 TB"
    if ext == "docx":
        doc = Document()
        doc.add_heading("Capacity", 1)
        doc.add_table(1, 1).cell(0, 0).text = "500 TB"
    elif ext == "xlsx":
        doc = Workbook()
        doc.active["C7"] = "500 TB"
    else:
        doc = Presentation()
        doc.slides.add_slide(doc.slide_layouts[5]).shapes.title.text = "500 TB"
    doc.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize("kind,ext,location", [
    ("rfp", "pdf", "page"), ("oem", "docx", "word"), ("rfp", "xlsx", "sheet"),
    ("oem", "pptx", "slide"), ("rfp", "txt", "lines"), ("oem", "csv", "csv"),
])
def test_postgres_docker_upload(pipeline, kind, ext, location):
    sessions, storage, queue = pipeline
    owner, doc = upload(sessions, storage, kind, ext, native_sample(ext))
    key = queue.run_once(isolated_reader)
    assert queue.status(key)["status"] == "complete", queue.status(key)
    assert queue.run_once(isolated_reader) is None
    name, parsed = load_preview(sessions, kind, owner, doc.id, key)
    assert name == doc.file_name and parsed.file_hash == doc.file_hash
    hits, more, skipped = search(sessions, kind, owner, "500 tb")
    assert not more and not skipped
    hit, = hits
    assert (hit.document_id, hit.job_id, hit.location.kind) == (doc.id, key, location)
    ref = parsed.source_reference(parsed.blocks[hit.order - 1].block_id, cell=hit.coordinates)
    assert ref["location"] == hit.location.model_dump(mode="json")
    if ext == "xlsx":
        assert ref["location"]["address"] == "C7"
    assert load_preview(sessions, kind, uuid4(), doc.id, key) is None
    assert search(sessions, kind, uuid4(), "500 TB") == ([], False, 0)
    retry = queue.enqueue(kind, doc.id, doc.file_hash)
    assert retry != key
    assert load_preview(sessions, kind, owner, doc.id, key) is None
    assert queue.cancel(retry)
    assert search(sessions, kind, owner, "500 TB") == ([], False, 0)


@pytest.mark.skipif(os.getenv("RUN_OCR_DOCKER_TEST") != "1", reason="Requires OCR image")
@pytest.mark.parametrize("kind,ext", [("rfp", "png"), ("oem", "jpeg"), ("rfp", "tiff")])
def test_review_stays_private(pipeline, kind, ext):
    sessions, storage, queue = pipeline
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=400, height=130)
        page.insert_text((25, 75), "Capacity 500 TB", fontsize=36)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(3, 3))
        stream = BytesIO()
        Image.frombytes("RGB", (pix.width, pix.height), pix.samples).save(stream, ext.upper())
    owner, doc = upload(sessions, storage, kind, ext, stream.getvalue())
    key = queue.run_once(isolated_reader)
    assert queue.status(key)["error_code"] == "ocr_pending"
    result = review_ocr(sessions, storage, isolated_reader, kind, owner, doc.id, key)
    words = [b for b in result.blocks if b.extraction.method == "ocr"]
    assert [b.text for b in words] == ["Capacity", "500", "TB"]
    with pytest.raises(ValueError):
        result.source_reference(words[0].block_id)
    assert load_preview(sessions, kind, owner, doc.id, key) is None
    assert search(sessions, kind, owner, "500") == ([], False, 0)
    with sessions() as session:
        job = session.get(ParsingJob, key)
        assert job.status == "partial" and job.result is None
