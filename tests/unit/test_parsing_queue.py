from importlib import import_module
from io import BytesIO
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from PIL import Image
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from backend.models import OEMDocument, OEMProduct, ParsingJob, Project, RFPDocument
from backend.schemas.parsing import ParsedDocument
from backend.services.document_parsing_service import parse_document
from backend.services.file_storage_service import FileStorageService
from backend.services.file_validation_service import FileValidationService
from backend.services.parsing_queue import ParsingQueue

pytestmark = pytest.mark.unit


@pytest.fixture
def queue(tmp_path):
    engine = create_engine("sqlite://")
    migration = import_module("migrations.versions.6bf87c21a902_parsing_jobs")
    with engine.begin() as conn:
        for model in (Project, OEMProduct, RFPDocument, OEMDocument):
            model.__table__.create(conn)
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
    yield ParsingQueue(sessionmaker(engine), FileStorageService(upload_dir=tmp_path))
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert not inspect(conn).has_table("parsing_jobs")
    engine.dispose()


def upload(queue, category="rfp", image=False):
    owner = uuid4()
    data, name = b"Capacity", "test.txt"
    if image:
        stream = BytesIO()
        Image.new("RGB", (10, 20)).save(stream, "PNG")
        data, name = stream.getvalue(), "test.png"
    stored = queue.storage.save_file(FileValidationService().validate(name, data), data, category, owner)
    fields = stored.model_dump(include={"file_name", "file_path", "file_size", "file_hash", "file_type"})
    with queue.sessions.begin() as session:
        if category == "rfp":
            session.add(Project(id=owner, name="Demo", customer_name="Customer"))
            session.add(RFPDocument(id=stored.document_id, project_id=owner, **fields))
        else:
            session.add(OEMProduct(id=owner, manufacturer="OEM", model_name="Demo", category="Storage"))
            session.add(OEMDocument(id=stored.document_id, product_id=owner,
                                    document_type="datasheet", **fields))
    return category, stored.document_id, stored.file_hash


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_complete(queue, category):
    args = upload(queue, category)
    key = queue.enqueue(*args)
    assert key == queue.enqueue(*args)
    assert queue.status(key)["status"] == "queued"
    assert queue.run_once(parse_document) == key
    assert queue.run_once(parse_document) is None
    assert not queue.cancel(key)
    assert queue.status(key)["status"] == "complete"
    with queue.sessions() as session:
        parsed = ParsedDocument.model_validate_json(session.get(ParsingJob, key).result)
        assert parsed.document_id == args[1]


def test_cancel_and_retry(queue):
    args = upload(queue)
    first = queue.enqueue(*args)
    assert queue.cancel(first)
    key = queue.enqueue(*args)
    assert first != key

    def reader(source, content):
        assert queue.status(key)["status"] == "running"
        assert queue.cancel(key)
        assert queue.enqueue(*args) != key
        return parse_document(source, content)

    queue.run_once(reader)
    assert queue.status(key)["status"] == "cancelled"
    assert queue.run_once(parse_document) != key
    with queue.sessions() as session:
        assert session.get(ParsingJob, key).result is None


@pytest.mark.parametrize("mode", ["disk", "database", "error", "partial", "identity"])
def test_no_publication(queue, tmp_path, mode):
    args = upload(queue, image=mode == "partial")
    with pytest.raises(ValueError):
        queue.enqueue(*args[:2], "0" * 64)
    key = queue.enqueue(*args)

    def reader(source, content):
        if mode == "disk":
            (tmp_path / source.file_path).write_bytes(content.lower())
        if mode == "database":
            with queue.sessions.begin() as session:
                session.get(RFPDocument, source.document_id).file_hash = "1" * 64
        if mode == "error":
            raise RuntimeError("private text")
        parsed = parse_document(source, content)
        if mode == "identity":
            return parsed.model_copy(update={"document_id": uuid4()})
        return parsed

    queue.run_once(reader)
    summary = queue.status(key)
    assert summary["status"] == ("partial" if mode == "partial" else "failed")
    assert "private" not in summary["error_code"]
    with queue.sessions() as session:
        assert session.get(ParsingJob, key).result is None


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_upload_hook(queue, category, enabled, monkeypatch):
    from backend.core.config import settings
    from backend.schemas.oem_document import OEMDocumentUpload
    from backend.schemas.rfp_document import RFPDocumentUpload
    from backend.services.oem_document_service import OEMDocumentService
    from backend.services.rfp_document_service import RFPDocumentService

    monkeypatch.setattr(settings, "PARSING_AUTO_QUEUE", enabled)
    owner = uuid4()
    with queue.sessions.begin() as session:
        if category == "rfp":
            session.add(Project(id=owner, name="Demo", customer_name="Example"))
            service = RFPDocumentService
            request = RFPDocumentUpload(project_id=owner, file_name="sample.txt", content=b"Example")
        else:
            session.add(OEMProduct(id=owner, manufacturer="OEM", model_name="Demo", category="Storage"))
            service = OEMDocumentService
            request = OEMDocumentUpload(product_id=owner, document_type="datasheet",
                                        file_name="sample.txt", content=b"Example")
    service(session_factory=queue.sessions, file_storage_service=queue.storage).upload_document(request)
    key = queue.run_once(parse_document)
    assert (key is not None) == enabled
    if enabled:
        assert queue.status(key)["status"] == "complete"


@pytest.mark.parametrize("category", ["rfp", "oem"])
def test_dashboard_scope_and_retry(queue, category):
    from backend.services.parsing_dashboard import documents, owners

    args = upload(queue, category)
    owner = next(iter(owners(queue.sessions, category)))
    assert not documents(queue.sessions, category, uuid4())
    assert documents(queue.sessions, category, owner)[0].status is None
    key = queue.enqueue(*args)
    queue.cancel(key)
    new_key = queue.enqueue(*args)
    queue.run_once(parse_document)
    rows = documents(queue.sessions, category, owner)
    assert len(rows) == 1 and rows[0].job == new_key
    assert rows[0].status == "complete" and not hasattr(rows[0], "result")



@pytest.mark.parametrize("kind", ["rfp", "oem"])
def test_preview_visibility(queue, kind):
    from backend.services.parsing_dashboard import owners
    from backend.services.parsing_preview import load_preview

    args = upload(queue, kind)
    owner = next(iter(owners(queue.sessions, kind)))
    job = queue.enqueue(*args)
    key = (queue.sessions, kind, owner, args[1], job)
    assert load_preview(*key) is None
    queue.run_once(parse_document)
    name, result = load_preview(*key)
    assert name == "test.txt" and result.blocks[0].text == "Capacity"
    assert load_preview(queue.sessions, kind, uuid4(), args[1], job) is None
    assert load_preview(queue.sessions, kind, owner, uuid4(), job) is None
    new_job = queue.enqueue(*args)
    assert load_preview(*key) is None
    queue.cancel(new_job)
    assert load_preview(*key) is None


def test_preview_rejects_mismatched_payload(queue):
    from backend.services.parsing_dashboard import owners
    from backend.services.parsing_preview import load_preview

    args = upload(queue)
    owner = next(iter(owners(queue.sessions, "rfp")))
    job = queue.enqueue(*args)
    queue.run_once(parse_document)
    with queue.sessions.begin() as session:
        row = session.get(ParsingJob, job)
        row.result = row.result.replace(str(args[1]), str(uuid4()))
    assert load_preview(queue.sessions, "rfp", owner, args[1], job) is None


def test_retry_order_after_clock_regression(queue):
    from datetime import UTC, datetime, timedelta
    from backend.services.parsing_dashboard import documents, owners

    args = upload(queue)
    owner = next(iter(owners(queue.sessions, "rfp")))
    original = queue.enqueue(*args)
    queue.run_once(parse_document)
    with queue.sessions.begin() as session:
        session.get(ParsingJob, original).created_at = datetime.now(UTC) + timedelta(seconds=5)
    retry = queue.enqueue(*args)
    assert documents(queue.sessions, "rfp", owner)[0].job == retry



@pytest.mark.parametrize("kind", ["rfp", "oem"])
def test_collection_search(queue, kind):
    from backend.services.collection_search import search
    from backend.services.parsing_dashboard import owners

    args = upload(queue, kind)
    owner = next(iter(owners(queue.sessions, kind)))
    key = queue.enqueue(*args)
    assert not search(queue.sessions, kind, owner, "Capacity")[0]
    queue.run_once(parse_document)
    hits, more, skipped = search(queue.sessions, kind, owner, "CAPACITY")
    assert len(hits) == 1 and hits[0].job_id == key and not more and not skipped
    assert not search(queue.sessions, kind, uuid4(), "Capacity")[0]
    queue.enqueue(*args)
    assert not search(queue.sessions, kind, owner, "Capacity")[0]
    with pytest.raises(ValueError):
        search(queue.sessions, kind, owner, "  ")


def test_search_multiple_documents_in_one_project(queue):
    from backend.services.collection_search import search
    from backend.services.parsing_dashboard import owners

    first = upload(queue)
    owner = next(iter(owners(queue.sessions, "rfp")))
    data = b"Minimum capacity 500 TB"
    stored = queue.storage.save_file(FileValidationService().validate("second.txt", data),
                                     data, "rfp", owner)
    with queue.sessions.begin() as session:
        session.add(RFPDocument(id=stored.document_id, project_id=owner,
                                **stored.model_dump(include={"file_name", "file_path", "file_size",
                                                             "file_hash", "file_type"})))
    second = ("rfp", stored.document_id, stored.file_hash)
    outside = upload(queue)
    for args in (first, second, outside):
        queue.enqueue(*args)
        queue.run_once(parse_document)
    hits, more, skipped = search(queue.sessions, "rfp", owner, "capacity")
    assert {h.document_id for h in hits} == {first[1], second[1]}
    assert not more and not skipped

@pytest.mark.parametrize("kind", ["rfp", "oem"])
def test_ocr_review_is_temporary_and_scoped(queue, kind):
    from backend.services.ocr_review import review_ocr
    from backend.services.parsing_dashboard import owners

    args = upload(queue, kind, image=True)
    owner, = owners(queue.sessions, kind)
    job = queue.enqueue(*args)
    queue.run_once(parse_document)

    def reader(source, data, *, ocr):
        assert ocr
        return parse_document(source, data)

    key = (kind, owner, args[1], job)
    assert review_ocr(queue.sessions, queue.storage, reader, *key).status == "partial"
    with queue.sessions() as session:
        assert session.get(ParsingJob, job).result is None
    with pytest.raises(ValueError):
        review_ocr(queue.sessions, queue.storage, reader, kind, uuid4(), args[1], job)

    def stale(source, data, *, ocr):
        queue.enqueue(*args)
        return reader(source, data, ocr=ocr)

    with pytest.raises(ValueError):
        review_ocr(queue.sessions, queue.storage, stale, *key)


def test_queue_routes_image_without_publishing(queue):
    args = upload(queue, image=True)
    key = queue.enqueue(*args)
    queue.run_once(parse_document)
    assert queue.status(key)["error_code"] == "ocr_pending"
    with queue.sessions() as session:
        assert session.get(ParsingJob, key).result is None


def test_queue_withholds_blank_complete_result(queue):
    args = upload(queue)
    key = queue.enqueue(*args)

    def blank(source, data):
        parsed = parse_document(source, data)
        block = parsed.blocks[0].model_copy(update={"kind": "blank", "text": None})
        return parsed.model_copy(update={"blocks": (block,)})

    queue.run_once(blank)
    assert queue.status(key)["status"] == "partial"
    assert queue.status(key)["error_code"] == "review_required"
    with queue.sessions() as session:
        assert session.get(ParsingJob, key).result is None



def test_persistent_pdf_review_and_retry(queue):
    from backend.models import PdfReview
    from backend.services.pdf_review import load_map, save_review, stage_map
    from tests.unit.test_pdf_parser import make
    from sqlalchemy import select

    with queue.sessions.begin() as session:
        PdfReview.__table__.create(session.connection())
    queue.map_writer = stage_map
    owner = uuid4()
    raw = make("mixed", "scan", "text")
    stored = queue.storage.save_file(FileValidationService().validate("sample.pdf", raw), raw, "rfp", owner)
    fields = stored.model_dump(include={"file_name", "file_path", "file_size", "file_hash", "file_type"})
    with queue.sessions.begin() as session:
        session.add(Project(id=owner, name="Demo", customer_name="Example"))
        session.add(RFPDocument(id=stored.document_id, project_id=owner, **fields))
    args = "rfp", stored.document_id, stored.file_hash
    job = queue.enqueue(*args)
    queue.run_once(parse_document)
    key = queue.sessions, queue.storage, None, "rfp", owner, stored.document_id, job
    source, pages, decisions, _ = load_map(*key)
    assert not decisions and len(pages) == 3
    with pytest.raises(ValueError):
        load_map(*key[:4], uuid4(), stored.document_id, job)
    save_review(queue.sessions, queue.storage, source, job, number=2, text="Checked", approve=True)
    assert load_map(*key)[2]["2"]["approved"]
    with queue.sessions() as session:
        assert session.scalar(select(ParsingJob.result).where(ParsingJob.id == job)) is None
    queue.enqueue(*args)
    with pytest.raises(ValueError):
        save_review(queue.sessions, queue.storage, source, job, number=2, text="Old")

