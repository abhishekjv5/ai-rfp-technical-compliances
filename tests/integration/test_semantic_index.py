from importlib import import_module
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.ai.contracts import Embedding, EmbeddingResult, Metadata
from backend.ai.semantic import EMB, Group, Plan, materialize
from backend.core.exceptions import AIResponseError
from backend.models import OEMDocument, OEMProduct, ParsingJob, Project, RFPDocument, SemanticChunk
from backend.semantic_index import prepare, publish
from backend.services.document_parsing_service import parse_document
from backend.services.file_storage_service import FileStorageService
from backend.services.file_validation_service import FileValidationService
from backend.services.parsing_queue import ParsingQueue

pytestmark = pytest.mark.integration


@pytest.fixture
def isolated(test_engine, tmp_path):
    migration = import_module("migrations.versions.ea251b932e71_semantic_chunks")
    with test_engine.connect() as conn:
        tx = conn.begin()
        try:
            schema = "semantic_" + uuid4().hex
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
            conn.exec_driver_sql(f"SET LOCAL search_path TO {schema}, public")
            for model in (Project, OEMProduct, RFPDocument, OEMDocument, ParsingJob):
                model.__table__.create(conn)
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
            yield sessionmaker(conn, join_transaction_mode="create_savepoint"), FileStorageService(upload_dir=tmp_path)
            with Operations.context(MigrationContext.configure(conn)):
                migration.downgrade()
        finally:
            tx.rollback()


@pytest.mark.parametrize("kind", ["rfp", "oem"])
def test_database_roundtrip(isolated, kind):
    sessions, storage = isolated
    owner = uuid4()
    raw = b"Capacity,500 TB"
    stored = storage.save_file(FileValidationService().validate("sample.csv", raw), raw, kind, owner)
    fields = stored.model_dump(include={"file_name", "file_path", "file_size", "file_hash", "file_type"})
    with sessions.begin() as s:
        if kind == "rfp":
            s.add(Project(id=owner, name="Demo", customer_name="Customer"))
            s.add(RFPDocument(id=stored.document_id, project_id=owner, **fields))
        else:
            s.add(OEMProduct(id=owner, manufacturer="OEM", model_name="Demo", category="Storage"))
            s.add(OEMDocument(id=stored.document_id, product_id=owner, document_type="datasheet", **fields))
    queue = ParsingQueue(sessions, storage)
    args = kind, stored.document_id, stored.file_hash
    job = queue.enqueue(*args)
    queue.run_once(parse_document)
    source, parsed, parts, pdf = prepare(sessions, storage, job)
    assert pdf is None
    request, refs = materialize(parts, Plan(groups=(Group(ids=(1, 2), context=()),)))
    def fixture(simulated):
        return request, refs, EmbeddingResult(profile=EMB.profile,
            items=(Embedding(source_id="0", vector=(0.5,)*1536),),
            metadata=Metadata(provider="test", requested_model="fixture", attempts=1,
                              simulated=simulated, elapsed_ms=1, request_id=request.request_id))
    with pytest.raises(AIResponseError):
        publish(sessions, storage, job, source, parsed, fixture(True))
    publish(sessions, storage, job, source, parsed, fixture(False))
    with sessions() as s:
        row = s.scalars(select(SemanticChunk)).one()
        assert len(row.embedding) == 1536 and row.content == "Capacity\n500 TB"
        assert row.sources[1]["cell"] == [1, 2]
    with pytest.raises(ValueError):
        prepare(sessions, storage, job)
    job = queue.enqueue(*args)
    queue.run_once(parse_document)
    source, parsed, _, _ = prepare(sessions, storage, job)
    queue.enqueue(*args)
    with pytest.raises(ValueError):
        publish(sessions, storage, job, source, parsed, fixture(False))
