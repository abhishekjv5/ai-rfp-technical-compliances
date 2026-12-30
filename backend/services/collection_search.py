"""Literal collection search over verified, current parser results."""

from dataclasses import dataclass
from uuid import UUID

from backend.schemas.parsing import Location
from backend.services.parsing_dashboard import documents
from backend.services.parsing_preview import load_preview

PAGE_SIZE = 10


@dataclass(frozen=True)
class Hit:
    document_id: UUID
    job_id: UUID
    name: str
    location: Location
    snippet: str
    block: int
    order: int
    cell: int | None
    coordinates: tuple[int, int] | None


def _excerpt(text, term):
    folded = text.casefold()
    offset = folded.find(term)
    if offset < 0:
        return None
    # A case fold can expand characters. Map the first match back to source text.
    if len(folded) != len(text):
        consumed = 0
        for index, char in enumerate(text):
            consumed += len(char.casefold())
            if consumed > offset:
                offset = index
                break
    start = max(0, offset - 60)
    end = offset + len(term) + 90
    return ("..." if start else "") + text[start:end] + ("..." if end < len(text) else "")


def _hits(parsed, name, job, term):
    matching_block = 0
    for block in parsed.blocks:
        if block.cells:
            matching_cell = 0
            for cell in block.cells:
                snippet = _excerpt(cell.text, term)
                if snippet is None:
                    continue
                if not matching_cell:
                    matching_block += 1
                matching_cell += 1
                yield Hit(parsed.document_id, job, name, cell.location, snippet,
                          matching_block, block.order, matching_cell, (cell.row, cell.column))
        elif block.text:
            snippet = _excerpt(block.text, term)
            if snippet is not None:
                matching_block += 1
                yield Hit(parsed.document_id, job, name, block.location, snippet,
                          matching_block, block.order, None, None)


def search(sessions, kind, owner, query, page=1):
    """Return a bounded page, whether another hit exists, and skipped result count."""
    term = query.strip().casefold()
    if not term or len(query) > 200 or page < 1 or kind not in ("rfp", "oem"):
        raise ValueError("Invalid search.")
    skip = (page - 1) * PAGE_SIZE
    hits = []
    unavailable = 0
    for row in documents(sessions, kind, owner):
        if row.status != "complete":
            continue
        try:
            result = load_preview(sessions, kind, owner, row.id, row.job)
        except ValueError:
            result = None
        if result is None:
            unavailable += 1
            continue
        name, parsed = result
        for hit in _hits(parsed, name, row.job, term):
            if skip:
                skip -= 1
            elif len(hits) < PAGE_SIZE:
                hits.append(hit)
            else:
                return hits, True, unavailable
        del parsed, result
    return hits, False, unavailable
