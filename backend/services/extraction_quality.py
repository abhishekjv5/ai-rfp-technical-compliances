"""Offline triage for parser outputs. No provider calls or automatic approvals."""

from dataclasses import dataclass
from typing import Literal

from backend.schemas.parsing import Location, ParsedDocument

Route = Literal["ready", "ocr_pending", "visual_review", "review_required", "extraction_failed"]
VISUAL = frozenset({
    "embedded_visual", "vector_layout_review", "group_layout_review", "visual_review",
    "reading_order_review", "unresolved_geometry", "empty_or_visual_shape",
})
# A review aid for the current English Tesseract adapter, not a probability.
REVIEW_SCORE = 80


def score_label(score: float | None) -> str:
    if score is None or not 0 <= score <= 100:
        return "Score unavailable"
    return "Check first" if score < REVIEW_SCORE else "Verify"


@dataclass(frozen=True)
class Finding:
    action: Route
    code: str
    location: Location | None


@dataclass(frozen=True)
class QualityReport:
    route: Route
    findings: tuple[Finding, ...]
    ocr_words: int
    low_scores: int
    missing_scores: int


def assess(document: ParsedDocument) -> QualityReport:
    findings = []
    words = low = missing = 0
    readable = False
    for block in document.blocks:
        if block.extraction.method == "ocr":
            words += 1
            label = score_label(block.extraction.raw_confidence)
            low += label == "Check first"
            missing += label == "Score unavailable"
        if document.status == "complete":
            if block.extraction.method != "native":
                findings.append(Finding("review_required", "unverified_extraction", block.location))
            elif block.kind in ("image", "diagram"):
                findings.append(Finding("visual_review", "unresolved_visual", block.location))
            if not readable:
                readable = bool((block.text or "").strip()) or any(c.text.strip() for c in block.cells)

    attempted = {i.location for i in document.issues
                 if i.code.startswith("ocr_") and i.code != "ocr_pending"}
    for issue in document.issues:
        if issue.severity == "warning":
            continue
        if issue.severity == "error":
            action = "extraction_failed"
        elif issue.code in ("ocr_pending", "mixed_image_review") and issue.location is not None and (
            issue.location.kind in ("frame", "page")
        ) and issue.location not in attempted:
            action = "ocr_pending"
        elif issue.code in VISUAL:
            action = "visual_review"
        else:
            action = "review_required"
        findings.append(Finding(action, issue.code, issue.location))

    if document.status == "complete" and not readable and not findings:
        findings.append(Finding("review_required", "no_extractable_content", None))
    if document.status != "complete" and not findings:
        findings.append(Finding("review_required", "incomplete", None))
    actions = {f.action for f in findings}
    # Offer OCR first when possible. Preserve the other findings for later review.
    priority = ("extraction_failed", "ocr_pending", "visual_review", "review_required")
    route = next((action for action in priority if action in actions), "ready")
    return QualityReport(route, tuple(findings), words, low, missing)
