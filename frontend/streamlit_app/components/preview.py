"""Search extracted content without rendering document text as Markdown."""

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from backend.services.parsing_preview import load_preview


def location_label(loc):
    if loc.kind == "page":
        return f"Page {loc.page}"
    if loc.kind == "slide":
        label = f"Slide {loc.slide}" + (" / Speaker notes" if loc.notes else "")
        if loc.shape_id:
            label += f" / Shape {loc.shape_id}"
        if loc.paragraph:
            label += f" / Paragraph {loc.paragraph}"
        return label
    if loc.kind == "word":
        label = f"Section {loc.section} / {loc.part.title()}"
        if loc.table:
            label += f" / Table {loc.table}"
        if loc.paragraph:
            label += f" / Paragraph {loc.paragraph}"
        return label
    if loc.kind == "sheet":
        hidden = loc.hidden or loc.row_hidden or loc.column_hidden
        return f"{loc.sheet} / {loc.address}" + (" (hidden)" if hidden else "")
    if loc.kind == "frame":
        return f"Frame {loc.frame}"
    lines = f"Line {loc.first}" if loc.first == loc.last else f"Lines {loc.first}-{loc.last}"
    if loc.kind == "csv":
        return f"Record {loc.record} / {lines}" + (f" / Column {loc.column}" if loc.column else "")
    return lines


def _matches(block, term):
    return (not term or term in (block.text or "").casefold()
            or any(term in cell.text.casefold() for cell in block.cells))


def show_preview(sessions, kind, owner, document_id, job_id):
    if st.button("Back to documents"):
        st.session_state["collection"] = "RFP projects" if kind == "rfp" else "OEM products"
        st.session_state["owner_" + kind] = owner
        del st.session_state["preview"]
        st.rerun()
    try:
        result = load_preview(sessions, kind, owner, document_id, job_id)
    except (ValueError, SQLAlchemyError):
        st.error("The saved result could not be verified. Refresh the document list.")
        return
    if result is None:
        st.warning("This result is no longer available. Return to the document list for its current status.")
        return
    name, parsed = result
    st.subheader("Extracted content")
    st.text(name)
    jump = st.session_state.pop("jump", None)
    if jump:
        query, matching_block, order, matching_cell = jump
        folded = query.strip().casefold()
        st.session_state[f"search_{job_id}"] = query
        st.session_state[f"block_{job_id}_{folded}"] = matching_block
        if matching_cell:
            st.session_state[f"cell_{job_id}_{order}_{folded}"] = matching_cell
    term = st.text_input("Search text and table cells", max_chars=200, key=f"search_{job_id}").strip().casefold()
    matches = [b for b in parsed.blocks if _matches(b, term)]
    if not matches:
        st.info("No matching text or cells. Clear the search to see all content.")
        return
    st.caption(f"{len(matches):,} of {len(parsed.blocks):,} blocks shown")
    index = st.number_input("Matching block" if term else "Block", min_value=1, max_value=len(matches),
                            step=1, key=f"block_{job_id}_{term}")
    block = matches[index - 1]
    st.text(f"{location_label(block.location)} / {block.kind.title()}")
    cell_key = None
    if block.cells:
        cells = [c for c in block.cells if not term or term in c.text.casefold()]
        if not cells:
            st.info("No matching cells in this table.")
            return
        position = st.number_input(f"Cell (1 to {len(cells):,})", min_value=1, max_value=len(cells),
                                   step=1, key=f"cell_{job_id}_{block.order}_{term}") - 1
        start = position // 50 * 50
        st.dataframe([{"Row": c.row, "Column": c.column, "Value": c.text,
                       "Rows spanned": c.row_span, "Columns spanned": c.column_span}
                      for c in cells[start:start+50]], hide_index=True)
        cell = cells[position]
        cell_key = (cell.row, cell.column)
        st.text(f"Row {cell.row}, column {cell.column} / {location_label(cell.location)}")
        if cell.text:
            st.code(cell.text, language=None, wrap_lines=True)
        else:
            st.caption("Empty cell")
    elif block.text:
        st.code(block.text, language=None, wrap_lines=True)
    elif block.kind == "blank":
        st.caption("Blank page")
        return
    else:
        st.caption("No text extracted for this block.")
    with st.expander("Source reference"):
        st.json(parsed.source_reference(block.block_id, cell=cell_key))
