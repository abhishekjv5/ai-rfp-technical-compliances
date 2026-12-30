"""Page-level review with searchable, non-published extraction suggestions."""

from functools import partial
import subprocess

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from backend.core.exceptions import ApplicationError
from backend.parsing_worker import isolated_reader
from backend.services.ocr_review import review_ocr
from backend.services.pdf_review import load_map, save_review


def show_map(sessions, storage, kind, owner, document_id, job_id):
    if st.button("Back to documents"):
        st.session_state["collection"] = "RFP projects" if kind == "rfp" else "OEM products"
        st.session_state["owner_" + kind] = owner
        del st.session_state["map_scope"]
        st.rerun()
    try:
        with st.spinner("Loading page inventory..."):
            source, pages, decisions, ai = load_map(
                sessions, storage, isolated_reader, kind, owner, document_id, job_id)
        st.subheader("Document map")
        st.text(source.file_name)
        labels = ai.get("pages", {})
        approved = sum(d["approved"] for d in decisions.values())
        metrics = st.columns(3)
        metrics[0].metric("PDF pages", len(pages))
        metrics[1].metric("OCR recommended", sum(p["action"] == "OCR recommended" for p in pages))
        metrics[2].metric("Pages approved", approved)
        st.caption("Headings and requirement candidates are suggestions. Repeated margin images may be "
                   "headers. Compare with the original PDF before approval.")
        with st.expander("Optional Gemini document map"):
            st.write("Local rules are active. The command below requests one full-PDF analysis from Google. "
                     "Use only for approved documents. Charges may apply. It does not run embeddings.")
            st.code(f".\\AI-RFP-AGENT\\Scripts\\python.exe -m backend.ai.map_pdf --job {job_id} --live",
                    language="powershell")
            if labels:
                st.text("Suggestions from " + ai["model"])
        topic = st.selectbox("Topic", ["All topics"] + sorted({t for p in pages for t in p["topics"]}))
        term = st.text_input("Find a section or phrase", placeholder="Try SAN storage", max_chars=150)
        query = " ".join(term.casefold().split())
        mode = st.selectbox("Show", ["All pages", "Requirement candidates", "OCR recommended",
                                     "Inspect visuals", "Pending review", "Approved"])
        rows = {}
        for page in pages:
            n = page["page"]
            label = labels.get(str(n), {})
            done = decisions.get(str(n), {}).get("approved", False)
            title = label.get("section") or " / ".join(page["titles"][:2]) or ", ".join(page["topics"])
            ids = set(page["candidates"]) | set(label.get("candidates", []))
            if topic != "All topics" and topic not in page["topics"]:
                continue
            if mode == "Requirement candidates" and not ids:
                continue
            if mode in ("OCR recommended", "Inspect visuals") and mode != page["action"]:
                continue
            if (mode == "Approved" and not done) or (mode == "Pending review" and done):
                continue
            text = " ".join([title] + [b["text"] for b in page["blocks"]])
            if query not in " ".join(text.casefold().split()):
                continue
            rows[n] = {"Page": n, "Section / topic": title or "Other", "Check": page["action"],
                       "Candidates": len(ids), "Approved": done}
        if not rows:
            st.info("No pages match. Clear a filter to widen the search.")
            return
        st.caption(f"{len(rows)} matching pages")
        st.dataframe(list(rows.values()), hide_index=True, height=min(310, 40 + 36*len(rows)))
        n = st.selectbox("Inspect page", list(rows))
        page = pages[n-1]
        label = labels.get(str(n), {})
        decision = decisions.get(str(n), {})
        st.text(f"Page {n} / {page['action']} / {page['images']} images / "
                f"{page['recurring']} repeated margin positions")
        if page["flags"]:
            st.caption("Parser flags include " + ", ".join(page["flags"]))
        if label:
            st.text(f"AI section suggestion / {label['section']} / Related pages {label['related']}")
            if label["unmatched"]:
                st.warning("Some AI excerpts could not be matched uniquely and were excluded.")
        ids = set(page["candidates"]) | set(label.get("candidates", []))
        with st.expander(f"Candidate requirements ({len(ids)})", expanded=bool(ids)):
            for block in page["blocks"]:
                if block["id"] in ids:
                    st.text(block["id"])
                    st.code(block["text"], language=None, wrap_lines=True)
        key = f"review_{job_id}_{n}"
        native = "\n".join(b["text"] for b in page["blocks"])
        with st.expander("Original extracted text"):
            st.text(native or "No native text.")
        if page["images"] and not decision.get("approved") and st.button("Read this page with local OCR"):
            with st.spinner(f"Reading page {n}..."):
                result = review_ocr(sessions, storage, partial(isolated_reader, review_page=n),
                                    kind, owner, document_id, job_id)
            words = [b.text for b in result.blocks if b.location.page == n and b.extraction.method == "ocr"]
            if words:
                st.session_state[key + "_ocr"] = " ".join(words)
            else:
                st.warning("No OCR text returned. Check the original page.")
        if key + "_ocr" in st.session_state:
            st.caption("OCR suggestion. Verify numbers and table order. Copy any needed corrections below.")
            st.code(st.session_state[key + "_ocr"], language=None, wrap_lines=True)
        st.caption("Saving a draft or approving this page records your review locally. "
                   "This does not publish a partial document or send it to an API.")
        if decision:
            st.text(("Approved" if decision["approved"] else "Draft") + " / " + decision["updated"])
        with st.form(key, clear_on_submit=True):
            text = st.text_area("Reviewed page text", decision.get("text", native), height=220, max_chars=100000)
            verified = st.checkbox("I checked this text, table relationships and units against the original page.")
            save = st.form_submit_button("Save draft")
            approve = st.form_submit_button("Approve page")
        if approve and (not verified or not text.strip()):
            st.warning("Verify the page and provide the reviewed text before approval.")
        elif save or approve:
            save_review(sessions, storage, source, job_id, number=n, text=text, approve=approve)
            st.rerun()
    except (SQLAlchemyError, ApplicationError, ValueError, subprocess.SubprocessError, OSError):
        st.error("Page review unavailable. Check the latest job, stored file and local reader.")
