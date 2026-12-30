"""Job-scoped, unpublished PDF review records for the local operator."""

from datetime import datetime, UTC
from hashlib import sha256

from sqlalchemy import select

from backend.models import Project, OEMProduct, ParsingJob, PdfReview
from backend.services.parsing_queue import _snapshot, SOURCES
from backend.services.pdf_map import build_map


def stage_map(session, job, parsed):
    session.add(PdfReview(job_id=job.id, pages=build_map(parsed), decisions={}, ai={}))


def current(session, job_id, lock=False):
    job = session.get(ParsingJob, job_id)
    if not job or job.status not in ("partial", "complete"):
        raise ValueError("Unavailable attempt.")
    source = _snapshot(session, job, lock=lock)
    kind = source.document_category
    parent = session.get(Project if kind == "rfp" else OEMProduct, source.owner_id)
    _, column = SOURCES[kind]
    latest = session.scalar(select(ParsingJob.id).where(column == source.document_id)
                            .order_by(ParsingJob.created_at.desc(), ParsingJob.id.desc()).limit(1))
    if (latest != job_id or source.file_type != "pdf" or source.file_hash != job.file_hash
            or not parent or (parent.status == "archived" if kind == "rfp" else not parent.is_active)):
        raise ValueError("Stale or inactive document.")
    return source


def load_map(sessions, storage, reader, kind, owner, document_id, job_id):
    with sessions() as session:
        source = current(session, job_id)
        if (source.document_category, source.owner_id, source.document_id) != (kind, owner, document_id):
            raise ValueError("Wrong collection.")
        saved = session.get(PdfReview, job_id)
        if saved:
            return source, saved.pages, saved.decisions, saved.ai
    data = storage.read_file(source.file_path, expected_size=source.file_size)
    if sha256(data).hexdigest() != source.file_hash:
        raise ValueError("Changed file.")
    parsed = reader(source, data)
    if (parsed.document_id, parsed.document_category, parsed.file_hash) != (document_id, kind, source.file_hash):
        raise ValueError("Wrong result.")
    pages = build_map(parsed)
    with sessions.begin() as session:
        if current(session, job_id, True) != source:
            raise ValueError("Stale attempt.")
        row = session.get(PdfReview, job_id)
        if row:
            return source, row.pages, row.decisions, row.ai
        session.add(PdfReview(job_id=job_id, pages=pages, decisions={}, ai={}))
    return source, pages, {}, {}


def save_review(sessions, storage, source, job_id, *, number=None, text=None, approve=False, ai=None):
    if not storage.verify_integrity(source.file_path, source.file_hash):
        raise ValueError("Changed file.")
    with sessions.begin() as session:
        if current(session, job_id, True) != source:
            raise ValueError("Stale attempt.")
        row = session.get(PdfReview, job_id, with_for_update=True)
        if not row:
            raise ValueError("Missing map.")
        if ai is not None:
            row.ai = ai
            return
        if (type(number) is not int or not 1 <= number <= len(row.pages)
                or not isinstance(text, str) or len(text) > 100000 or (approve and not text.strip())):
            raise ValueError("Invalid page review.")
        decision = dict(text=text, approved=approve, updated=datetime.now(UTC).isoformat())
        row.decisions = {**row.decisions, str(number): decision}
