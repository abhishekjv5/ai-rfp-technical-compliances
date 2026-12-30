"""Transactional parsing queue for trusted callers and an externally isolated reader."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import func, select

from backend.core.config import settings
from backend.core.file_formats import MIME_TYPES
from backend.models import OEMDocument, ParsingJob, RFPDocument
from backend.schemas.file import StoredFile
from backend.schemas.parsing import ParsedDocument
from backend.services.extraction_quality import assess
from backend.services.file_validation_service import FileValidationService

# Bump on changes to reader versions, extraction settings or routing policy.
REVISION = "native-v1"
SOURCES = {"rfp": (RFPDocument, ParsingJob.rfp_id), "oem": (OEMDocument, ParsingJob.oem_id)}
ACTIVE = ("queued", "running")


def stage_upload(session, stored: StoredFile):
    """Add the initial attempt atomically. Workers only see committed rows."""
    if not settings.PARSING_AUTO_QUEUE:
        return
    _, column = SOURCES[stored.document_category]
    session.add(ParsingJob(id=uuid4(), **{column.key: stored.document_id},
                           file_hash=stored.file_hash, revision=REVISION, status="queued"))
    session.flush()


def _source(session, category, document_id, *, lock=False):
    model, _ = SOURCES[category]
    doc = session.get(model, document_id, with_for_update=lock)
    if doc is None or (category == "oem" and not doc.is_active):
        raise ValueError("Document is unavailable.")
    owner = doc.project_id if category == "rfp" else doc.product_id
    if doc.file_path != f"{category}/{owner}/{doc.id}.{doc.file_type}":
        raise ValueError("Invalid document path.")
    return StoredFile(document_id=doc.id, document_category=category, owner_id=owner,
                      file_name=doc.file_name, file_type=doc.file_type, file_path=doc.file_path,
                      file_hash=doc.file_hash, file_size=doc.file_size, mime_type=MIME_TYPES[doc.file_type])


def _snapshot(session, job, *, lock=False):
    if job.rfp_id is not None:
        return _source(session, "rfp", job.rfp_id, lock=lock)
    return _source(session, "oem", job.oem_id, lock=lock)


def _finish(job, status, code=None, result=None):
    job.status = status
    job.error_code = code
    job.finished_at = func.now()
    job.result = result


class ParsingQueue:
    """Own short transactions. Authorize the document before calling this service."""

    def __init__(self, sessions, storage, *, map_writer=None):
        self.map_writer = map_writer
        self.sessions = sessions
        self.storage = storage

    def enqueue(self, category, document_id, expected_hash):
        if category not in SOURCES:
            raise ValueError("Unknown document category.")
        with self.sessions.begin() as session:
            source = _source(session, category, document_id, lock=True)
            if source.file_hash != expected_hash:
                raise ValueError("Source has changed.")
            _, column = SOURCES[category]
            existing = session.scalar(select(ParsingJob).where(
                column == document_id, ParsingJob.status.in_(ACTIVE)))
            if existing:
                if existing.file_hash != expected_hash or existing.revision != REVISION:
                    raise ValueError("Cancel the superseded attempt before resubmitting.")
                return existing.id
            # The source lock serializes submissions even when the clock repeats or regresses.
            previous = session.scalar(select(func.max(ParsingJob.created_at)).where(column == document_id))
            created = datetime.now(UTC)
            if previous is not None:
                if previous.tzinfo is None:
                    previous = previous.replace(tzinfo=UTC)
                created = max(created, previous + timedelta(microseconds=1))
            key = uuid4()
            session.add(ParsingJob(id=key, **{column.key: document_id}, status="queued",
                                   file_hash=expected_hash, revision=REVISION, created_at=created))
            return key

    def status(self, key):
        with self.sessions() as session:
            return session.execute(select(ParsingJob.status, ParsingJob.error_code,
                                          ParsingJob.created_at, ParsingJob.started_at,
                                          ParsingJob.finished_at).where(ParsingJob.id == key)).one()._asdict()

    def cancel(self, key):
        """Revoke publication immediately, including for an in-flight reader."""
        with self.sessions.begin() as session:
            job = session.get(ParsingJob, key, with_for_update=True)
            if job is None or job.status not in ACTIVE:
                return False
            _finish(job, "cancelled")
            return True

    def _claim(self):
        with self.sessions.begin() as session:
            job = session.scalar(select(ParsingJob).where(ParsingJob.status == "queued")
                                 .order_by(ParsingJob.created_at, ParsingJob.id)
                                 .limit(1).with_for_update(skip_locked=True))
            if job is None:
                return None, None
            try:
                source = _snapshot(session, job)
                if source.file_hash != job.file_hash or job.revision != REVISION:
                    raise ValueError
            except (KeyError, ValueError):
                _finish(job, "failed", "stale_source")
                return job.id, None
            job.status = "running"
            job.started_at = func.now()
            return job.id, source

    def run_once(self, reader):
        """Process at most one attempt. Supply a restricted reader accepting metadata and bytes."""
        key, source = self._claim()
        if source is None:
            return key
        status, code, payload = "failed", "source_unavailable", None
        try:
            if source.file_size > FileValidationService().max_upload_bytes:
                raise ValueError
            data = self.storage.read_file(source.file_path, expected_size=source.file_size)
            if sha256(data).hexdigest() != source.file_hash:
                raise ValueError
            code = "reader_failed"
            parsed = reader(source, data)
            if not isinstance(parsed, ParsedDocument) or (
                parsed.document_category, parsed.document_id, parsed.file_type, parsed.file_hash
            ) != (source.document_category, source.document_id, source.file_type, source.file_hash):
                raise ValueError
            code = "stale_source"
            if not self.storage.verify_integrity(source.file_path, source.file_hash):
                raise ValueError
            route = assess(parsed).route
            if route == "ready":
                payload = parsed.model_dump_json()
                status, code = "complete", None
            elif route != "extraction_failed":
                status, code = "partial", route
            else:
                code = "extraction_failed"
        except Exception:
            # Never persist exception strings or source data from a failed reader.
            status, payload = "failed", None

        with self.sessions.begin() as session:
            try:
                current = _source(session, source.document_category, source.document_id, lock=True)
            except (KeyError, ValueError):
                current = None
            job = session.get(ParsingJob, key, with_for_update=True)
            if job is not None and job.status == "running":
                if current != source or job.file_hash != source.file_hash or job.revision != REVISION:
                    _finish(job, "failed", "stale_source")
                else:
                    if (self.map_writer and source.file_type == "pdf"
                            and status in ("complete", "partial")):
                        self.map_writer(session, job, parsed)
                    _finish(job, status, code, payload)
        return key
