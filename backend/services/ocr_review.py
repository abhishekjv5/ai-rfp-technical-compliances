"""On-demand, non-publishing OCR for a current partial job."""

from hashlib import sha256

from sqlalchemy import select

from backend.core.config import settings
from backend.models import OEMProduct, ParsingJob, Project
from backend.services.parsing_queue import SOURCES, _source


def _current(sessions, kind, owner, document_id, job_id):
    if kind not in SOURCES:
        raise ValueError("Unknown collection.")
    _, column = SOURCES[kind]
    with sessions() as session:
        parent = session.get(Project if kind == "rfp" else OEMProduct, owner)
        if parent is None or (parent.status == "archived" if kind == "rfp" else not parent.is_active):
            raise ValueError("Collection unavailable.")
        source = _source(session, kind, document_id)
        latest = session.execute(
            select(ParsingJob.id, ParsingJob.status, ParsingJob.file_hash)
            .where(column == document_id)
            .order_by(ParsingJob.created_at.desc(), ParsingJob.id.desc()).limit(1)
        ).first()
        if (source.owner_id != owner or latest != (job_id, "partial", source.file_hash)
                or source.file_type not in {"png", "jpeg", "jpg", "tiff", "tif", "pdf"}
                or source.file_size > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024):
            raise ValueError("OCR review unavailable.")
        return source


def review_ocr(sessions, storage, reader, kind, owner, document_id, job_id):
    """Caller authorizes access. Release all sessions before running the reader."""
    key = (sessions, kind, owner, document_id, job_id)
    source = _current(*key)
    data = storage.read_file(source.file_path, expected_size=source.file_size)
    if sha256(data).hexdigest() != source.file_hash:
        raise ValueError("Source changed.")
    result = reader(source, data, ocr=True)
    if ((result.status, result.document_category, result.document_id, result.file_hash, result.file_type)
            != ("partial", kind, document_id, source.file_hash, source.file_type)
            or not storage.verify_integrity(source.file_path, source.file_hash)
            or _current(*key) != source):
        raise ValueError("Review no longer available.")
    return result
