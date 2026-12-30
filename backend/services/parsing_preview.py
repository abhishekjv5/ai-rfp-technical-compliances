"""Load only the current, complete result within the selected collection."""

from sqlalchemy import select

from backend.models import OEMDocument, OEMProduct, ParsingJob, Project, RFPDocument
from backend.schemas.parsing import ParsedDocument
from backend.services.extraction_quality import assess


def load_preview(sessions, kind, owner, document_id, job_id):
    if kind == "rfp":
        doc, parent, source, owner_key = RFPDocument, Project, ParsingJob.rfp_id, RFPDocument.project_id
        visible = Project.status != "archived"
    elif kind == "oem":
        doc, parent, source, owner_key = OEMDocument, OEMProduct, ParsingJob.oem_id, OEMDocument.product_id
        visible = OEMProduct.is_active & OEMDocument.is_active
    else:
        raise ValueError("Invalid collection.")
    latest = (select(ParsingJob.id).where(source == document_id)
              .order_by(ParsingJob.created_at.desc(), ParsingJob.id.desc())
              .limit(1).correlate(None).scalar_subquery())
    query = (select(doc.file_name, doc.file_type, doc.file_hash, ParsingJob.result)
             .select_from(doc).join(parent, parent.id == owner_key).join(ParsingJob, source == doc.id)
             .where(doc.id == document_id, owner_key == owner, visible,
                    ParsingJob.id == job_id, ParsingJob.id == latest,
                    ParsingJob.status == "complete", ParsingJob.file_hash == doc.file_hash))
    with sessions() as session:
        row = session.execute(query).one_or_none()
    if row is None:
        return None
    parsed = ParsedDocument.model_validate_json(row.result)
    if (parsed.status, parsed.document_category, parsed.document_id, parsed.file_hash, parsed.file_type) != (
            "complete", kind, document_id, row.file_hash, row.file_type):
        return None
    if assess(parsed).route != "ready":
        return None
    return row.file_name, parsed
