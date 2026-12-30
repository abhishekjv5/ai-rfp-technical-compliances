"""Search completed documents in one selected project or product."""

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from backend.services.collection_search import search
from frontend.streamlit_app.components.preview import location_label


@st.fragment
def collection_search(sessions, kind, owner):
    scope = f"{kind}_{owner}"
    state = "results_" + scope
    previous, page = st.session_state.get(state, ("", 1))
    with st.form("collection_" + scope):
        query = st.text_input("Search completed documents", value=previous, max_chars=200,
                              placeholder="Enter a phrase, model number or specification")
        submitted = st.form_submit_button("Search")
    if submitted:
        previous, page = query.strip(), 1
        st.session_state[state] = (previous, page)
    if not previous:
        return
    try:
        hits, more, skipped = search(sessions, kind, owner, previous, page)
    except SQLAlchemyError:
        st.error("Search is unavailable. Check the database connection.")
        return
    if skipped:
        st.warning(f"Could not verify {skipped} saved results. They were excluded.")
    if not hits:
        st.info("No matches on this page. Only completed documents are searched.")
    for hit in hits:
        with st.container(border=True):
            body, action = st.columns([5, 2])
            body.text(hit.name)
            label = location_label(hit.location)
            if hit.coordinates:
                label += f" / Row {hit.coordinates[0]}, column {hit.coordinates[1]}"
            body.text(label)
            st.text(hit.snippet)
            if action.button("Open match", key=f"hit_{hit.job_id}_{hit.order}_{hit.cell}"):
                st.session_state["preview"] = (kind, owner, hit.document_id, hit.job_id)
                st.session_state["jump"] = (previous, hit.block, hit.order, hit.cell)
                st.rerun()
    if page > 1 or more:
        left, middle, right = st.columns(3)
        middle.caption(f"Page {page}")
        if left.button("Previous", disabled=page == 1):
            st.session_state[state] = (previous, page - 1)
            st.rerun()
        if right.button("Next", disabled=not more):
            st.session_state[state] = (previous, page + 1)
            st.rerun()
    if st.button("Clear results"):
        del st.session_state[state]
        st.rerun()
