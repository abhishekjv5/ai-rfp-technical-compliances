"""Local, single-operator Streamlit document console."""

import streamlit as st
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from frontend.streamlit_app.components.preview import show_preview
from frontend.streamlit_app.components.pdf_map import show_map
from frontend.streamlit_app.components.ocr_review import show_ocr
from frontend.streamlit_app.components.collection_search import collection_search
from backend.core.config import settings
from backend.core.exceptions import ApplicationError
from backend.core.file_formats import UPLOAD_TYPES
from backend.database.connection import SessionLocal
from backend.schemas.oem_document import OEMDocumentType, OEMDocumentUpload
from backend.schemas.oem_product import OEMProductCreate
from backend.schemas.project import ProjectCreate
from backend.schemas.rfp_document import RFPDocumentUpload
from backend.services.file_storage_service import FileStorageService
from backend.services.oem_document_service import OEMDocumentService
from backend.services.oem_product_service import OEMProductService
from backend.services.parsing_dashboard import documents, owners
from backend.services.parsing_queue import ParsingQueue
from backend.services.project_service import ProjectService
from backend.services.rfp_document_service import RFPDocumentService

LABELS = {None: "Not queued", "queued": "Queued", "running": "Parsing", "complete": "Complete",
          "partial": "Needs review", "cancelled": "Cancelled", "failed": "Failed"}
REASONS = {"stale_source": "The source or parser revision changed.",
           "source_unavailable": "Check the stored file and its integrity.",
           "reader_failed": "Check Docker and the parser image before retrying.",
           "extraction_failed": "The reader could not extract this document.",
           "ocr_pending": "Image content detected. Open Document map to find sections and check whether OCR is needed.",
           "visual_review": "Compare the layout, diagrams or tables with the original document.",
           "review_required": "Incomplete extraction. Evidence is withheld until reviewed."}


def add_owner(kind):
    with st.form("create_" + kind, clear_on_submit=True):
        if kind == "rfp":
            name = st.text_input("Project name")
            customer = st.text_input("Customer")
            if st.form_submit_button("Create project", type="primary"):
                return ProjectService().create_project(ProjectCreate(name=name, customer_name=customer)).id
        else:
            maker = st.text_input("Manufacturer")
            model = st.text_input("Model")
            category = st.text_input("Product category")
            if st.form_submit_button("Create product", type="primary"):
                return OEMProductService().create_product(OEMProductCreate(
                    manufacturer=maker, model_name=model, category=category)).id


def upload(kind, owner):
    with st.form(f"upload_{kind}_{owner}", clear_on_submit=True):
        file = st.file_uploader("Choose a document", type=sorted(UPLOAD_TYPES))
        if kind == "oem":
            doc_type = st.selectbox("Document type", list(OEMDocumentType),
                                    format_func=lambda item: item.value.replace("_", " ").title())
        if st.form_submit_button("Upload document", type="primary"):
            if file is None:
                st.warning("Choose a file first.")
                return
            if kind == "rfp":
                RFPDocumentService().upload_document(RFPDocumentUpload(
                    project_id=owner, file_name=file.name, content=file.getvalue()))
            else:
                OEMDocumentService().upload_document(OEMDocumentUpload(
                    product_id=owner, file_name=file.name, content=file.getvalue(), document_type=doc_type))
            st.toast("Document uploaded")


@st.fragment(run_every=5)
def monitor(kind, owner):
    try:
        rows = documents(SessionLocal, kind, owner)
        st.subheader("Parsing activity")
        if not rows:
            st.info("Upload a document to see its parsing status here.")
            return
        complete = sum(row.status == "complete" for row in rows)
        active = sum(row.status in ("queued", "running") for row in rows)
        review = sum(row.status == "partial" for row in rows)
        st.progress(complete / len(rows), text=f"{complete} of {len(rows)} complete  /  {active} active  /  {review} need review")
        st.caption("Updates every 5 seconds. Cancelling prevents publication. A running reader may take time to exit.")
        queue = ParsingQueue(SessionLocal, FileStorageService())
        for row in rows:
            with st.container(border=True):
                title, state, action = st.columns([5, 2, 2], vertical_alignment="center")
                title.text(row.file_name)
                title.caption(f"{row.file_size:,} bytes")
                state.write(LABELS[row.status])
                if row.status in ("queued", "running"):
                    if action.button("Cancel", key=f"cancel_{row.job}"):
                        changed = queue.cancel(row.job)
                        st.toast("Parsing cancelled" if changed else "This job already finished")
                        st.rerun()
                elif row.status == "complete":
                    if action.button("Preview", key=f"preview_{row.job}"):
                        st.session_state["preview"] = (kind, owner, row.id, row.job)
                        st.rerun()
                else:
                    label = "Parse" if row.status is None else "Retry"
                    if action.button(label, key=f"parse_{row.id}_{row.job}"):
                        queue.enqueue(kind, row.id, row.file_hash)
                        st.toast("Parsing queued")
                        st.rerun()
                if row.status == "partial" and row.error_code in ("ocr_pending", "review_required") and row.file_name.lower().endswith(
                    (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
                ):
                    if st.button("Review OCR", key=f"ocr_{row.job}"):
                        show_ocr(SessionLocal, queue.storage, kind, owner, row.id, row.job,
                                 pdf=row.file_name.lower().endswith(".pdf"))
                if row.status in ("complete", "partial") and row.file_name.lower().endswith(".pdf"):
                    if st.button("Document map", key=f"map_{row.job}"):
                        st.session_state["map_scope"] = (kind, owner, row.id, row.job)
                        st.rerun()
                if row.error_code:
                    st.caption(REASONS.get(row.error_code, "Check the source document before retrying."))
    except (SQLAlchemyError, ApplicationError, ValueError):
        st.error("Could not refresh this document list. Check the database and reload the page.")


def main():
    st.set_page_config(page_title="RFP Compliance | Documents", layout="centered")
    st.caption("RFP COMPLIANCE PORTAL")
    st.title("Documents")
    if "map_scope" in st.session_state:
        show_map(SessionLocal, FileStorageService(), *st.session_state["map_scope"])
        return
    if "preview" in st.session_state:
        show_preview(SessionLocal, *st.session_state["preview"])
        return
    kind = "rfp" if st.radio("Document collection", ["RFP projects", "OEM products"],
                             horizontal=True, key="collection", label_visibility="collapsed") == "RFP projects" else "oem"
    noun = "project" if kind == "rfp" else "product"
    choices = owners(SessionLocal, kind)
    with st.expander("New " + noun, expanded=not choices):
        created = add_owner(kind)
        if created:
            st.session_state["owner_" + kind] = created
            st.rerun()
    if not choices:
        st.info(f"Create a {noun} to start uploading documents.")
        return
    owner = st.selectbox(noun.title(), list(choices), format_func=choices.get, key="owner_" + kind)
    st.caption("Uploads are queued automatically." if settings.PARSING_AUTO_QUEUE else
               "Use Parse after uploading to start extraction.")
    upload(kind, owner)
    collection_search(SessionLocal, kind, owner)
    monitor(kind, owner)


if __name__ == "__main__":
    try:
        main()
    except ApplicationError as error:
        st.error(error.message)
    except ValidationError:
        st.error("Check the required fields and file details.")
    except SQLAlchemyError:
        st.error("The document database is unavailable. Check the connection and migrations.")
