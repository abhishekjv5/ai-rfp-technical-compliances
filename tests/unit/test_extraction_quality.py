from uuid import uuid4

import pytest

from backend.schemas.parsing import Block, Extraction, Issue, Page, ParsedDocument
from backend.services.extraction_quality import assess

pytestmark = pytest.mark.unit
PAGE = Page(kind="page", page=1)


def sample(*codes, status="partial", blocks=(), severity="review"):
    return ParsedDocument(
        document_id=uuid4(), document_category="rfp", file_type="pdf", file_hash="a"*64,
        parser="fixture", parser_version="1", config_version="test", status=status,
        blocks=blocks, issues=tuple(Issue(code=c, location=PAGE, severity=severity) for c in codes),
    )


def block(index=1, kind="paragraph", method="native", score=None):
    return Block(block_id=str(index), order=index, location=PAGE, kind=kind,
                 text="100 TB" if kind == "paragraph" else None,
                 extraction=Extraction(method=method, engine="fixture", version="1",
                                       raw_confidence=score))


@pytest.mark.parametrize("code,route", [
    ("ocr_pending", "ocr_pending"), ("mixed_image_review", "ocr_pending"),
    ("reading_order_review", "visual_review"), ("embedded_visual", "visual_review"),
    ("hidden_text", "review_required"), ("unknown_issue", "review_required"),
    ("ocr_unavailable", "review_required"),
])
def test_issue_routes(code, route):
    report = assess(sample(code))
    assert report.route == route
    assert report.findings[0].location == PAGE


def test_mixed_page_does_not_loop():
    result = assess(sample("mixed_image_review", "ocr_review_required"))
    assert result.route == "review_required"
    assert len(result.findings) == 2


def test_all_findings_preserved():
    report = assess(sample("ocr_pending", "reading_order_review", "hidden_text"))
    assert report.route == "ocr_pending"
    assert len(report.findings) == 3


def test_confidence_does_not_authorize():
    blocks = tuple(block(i, method="ocr", score=s)
                   for i, s in enumerate([None, -1, 79, 80, 100], 1))
    report = assess(sample("ocr_review_required", blocks=blocks))
    assert (report.ocr_words, report.low_scores, report.missing_scores) == (5, 1, 2)
    assert report.route == "review_required"
    assert assess(sample(status="complete", blocks=blocks)).route == "review_required"


def test_failed():
    assert assess(sample("reader_failed", status="failed", severity="error")).route == "extraction_failed"


def test_complete():
    assert assess(sample("warning", severity="warning", status="complete", blocks=(block(),))).route == "ready"
    assert assess(sample(status="complete", blocks=(block(kind="blank"),))).route == "review_required"
    assert assess(sample(status="complete", blocks=(block(kind="image"),))).route == "visual_review"
