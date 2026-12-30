"""Temporary OCR inspection for the single-operator console."""

import subprocess
from functools import partial

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from backend.core.exceptions import ApplicationError
from backend.parsing_worker import isolated_reader
from backend.services.ocr_review import review_ocr
from backend.services.extraction_quality import assess, score_label, REVIEW_SCORE


def _native(source, data, *, ocr):
    return isolated_reader(source, data)


@st.dialog("Review scanned text", width="large")
def show_ocr(sessions, storage, kind, owner, document_id, job_id, *, pdf=False):
    try:
        args = (kind, owner, document_id, job_id)
        reader = isolated_reader
        if pdf:
            with st.spinner("Checking PDF pages locally..."):
                inventory = review_ocr(sessions, storage, _native, *args)
            images = {b.location.page for b in inventory.blocks if b.kind == "image"}
            native = {b.location.page for b in inventory.blocks if b.text}
            if not images:
                st.info("No image pages to recognize. Check the original PDF for layout issues.")
                return
            st.caption(f"{len(images - native)} image-only pages and {len(images & native)} pages "
                       "with both text and images. OCR runs on one selected page at a time.")
            with st.form(f"page_picker_{job_id}"):
                page = st.selectbox("PDF page", sorted(images), index=sorted(images).index(min(images - native or images)))
                submitted = st.form_submit_button("Read page")
            if not submitted:
                return
            reader = partial(isolated_reader, review_page=page)
        message = f"Reading page {page} locally..." if pdf else "Reading English text locally..."
        with st.spinner(message):
            result = review_ocr(sessions, storage, reader, *args)
        if pdf and any(block.location.page != page for block in result.blocks):
            raise ValueError("Unexpected page.")
    except subprocess.TimeoutExpired:
        st.error("Local OCR exceeded its time limit. No results were saved.")
        return
    except (ApplicationError, SQLAlchemyError, ValueError, OSError, subprocess.SubprocessError):
        st.error("OCR unavailable. Check the current job and local OCR image.")
        return
    st.caption("For inspection only. Compare with the original before relying on quantities or units. "
               "Closing this view discards the results. Nothing is added to search.")
    words = [b for b in result.blocks if b.extraction.method == "ocr"]
    if not words:
        st.warning("No OCR words were available for this document.")
    other = sorted({i.code for i in result.issues if i.code not in ("ocr_review_required", "page_review_only")})
    if other:
        st.text("Review flags: " + ", ".join(other))
    if words:
        report = assess(result)
        st.caption(f"{report.ocr_words} words. {report.low_scores} below {REVIEW_SCORE} "
                   f"and {report.missing_scores} without a usable score. Verify all quantities.")
        rows = []
        for word in words:
            loc = word.location
            region = loc.geometry.region
            rows.append({
                "Page / frame": loc.page if loc.kind == "page" else loc.frame,
                "Word": word.text,
                "Review": score_label(word.extraction.raw_confidence),
                "OCR score (0-100)": word.extraction.raw_confidence,
                "Left": region.left, "Top": region.top,
                "Right": region.right, "Bottom": region.bottom,
            })
        st.caption("Positions are fractions of the original width and height from the top left.")
        st.dataframe(rows, hide_index=True)
