"""Read the latest attempt for each document without loading extracted content."""

from sqlalchemy import and_, func, select

from backend.models import OEMDocument, OEMProduct, ParsingJob, Project, RFPDocument


def owners(sessions, category):
    with sessions() as session:
        if category == "rfp":
            query = select(Project.id, Project.name, Project.customer_name).where(
                Project.status != "archived").order_by(Project.name, Project.id)
        else:
            query = select(OEMProduct.id, OEMProduct.manufacturer, OEMProduct.model_name).where(
                OEMProduct.is_active).order_by(OEMProduct.manufacturer, OEMProduct.model_name)
        return {key: f"{first} / {second}  ({str(key)[:8]})" for key, first, second in session.execute(query)}


def documents(sessions, category, owner):
    if category == "rfp":
        doc, source = RFPDocument, ParsingJob.rfp_id
        scope = RFPDocument.project_id == owner
    else:
        doc, source = OEMDocument, ParsingJob.oem_id
        scope = and_(OEMDocument.product_id == owner, OEMDocument.is_active)
    latest = select(
        source.label("source"), ParsingJob.id.label("job"), ParsingJob.status,
        ParsingJob.error_code, ParsingJob.started_at,
        func.row_number().over(partition_by=source, order_by=(
            ParsingJob.created_at.desc(), ParsingJob.id.desc())).label("position"),
    ).join(doc, doc.id == source).where(scope).subquery()
    query = select(
        doc.id, doc.file_name, doc.file_hash, doc.file_size,
        latest.c.job, latest.c.status, latest.c.error_code, latest.c.started_at,
    ).outerjoin(latest, and_(latest.c.source == doc.id, latest.c.position == 1)).where(
        scope).order_by(doc.uploaded_at.desc(), doc.id)
    with sessions() as session:
        return session.execute(query).all()
