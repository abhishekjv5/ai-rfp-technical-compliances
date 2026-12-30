"""Page inventory and candidate requirements. These are review aids, never evidence."""

import re
from collections import Counter, defaultdict

TOPICS = {
    "Contents": r"\b(?:table of contents|contents|index of annexures)\b",
    "Technical": r"\b(?:technical specifications?|san storage|server specifications?|storage array|raid|iops|fibre channel|nvme|controller|bandwidth|processor|firewall|switches)\b",
    "Eligibility": r"\b(?:eligibility|pre[- ]qualification|turnover|disqualif\w*)\b",
    "Scope": r"\bscope of (?:work|services|supply)\b",
    "Commercial": r"\b(?:commercial bid|payment terms|price schedule|liquidated damages|earnest money)\b",
    "Annexure": r"\b(?:annexure|appendix|schedule)\s*[-:]?\s*[\dA-Z]+\b",
    "Warranty and support": r"\b(?:warranty|service level agreement|support period|AMC)\b",
}
REQUIREMENT = re.compile(r"\b(?:shall|must|mandatory|required|minimum|maximum|at least|should)\b|\d\s*(?:GB|TB|PB|Gbps|IOPS|GHz|MHz)\b", re.I)
HEAD = re.compile(r"^(?:[A-Z]|\d+(?:\.\d+)*)[.)]?\s+[A-Z][A-Z /&()-]{3,70}$|^(?:ANNEXURE|APPENDIX|SCOPE OF WORK|TECHNICAL SPECIFICATIONS?|TABLE OF CONTENTS)\b", re.I)


def _margin(block):
    if not block.location.geometry:
        return None
    r = block.location.geometry.region
    if (r.bottom <= .16 or r.top >= .84) and (r.right-r.left)*(r.bottom-r.top) < .04:
        return tuple(round(x, 3) for x in (r.left, r.top, r.right, r.bottom))
    return None


def build_map(parsed):
    if parsed.file_type != "pdf" or parsed.status == "failed":
        raise ValueError("Expected a readable PDF.")
    blocks, warnings = defaultdict(list), defaultdict(set)
    for b in parsed.blocks:
        blocks[b.location.page].append(b)
    for issue in parsed.issues:
        warnings[issue.location.page if issue.location else 0].add(issue.code)
    if not blocks or sorted(blocks) != list(range(1, max(blocks)+1)):
        raise ValueError("Missing pages.")
    margins = Counter(key for group in blocks.values() for key in
                      {_margin(b) for b in group if b.kind == "image"} if key)
    repeated = {k for k, v in margins.items() if v >= 3 and v >= .65 * len(blocks)}
    pages = []
    for number in sorted(blocks):
        group = blocks[number]
        texts = [{"id": b.block_id, "text": b.text} for b in group if b.text]
        text = " ".join(" ".join(t["text"].split()) for t in texts)
        images = [b for b in group if b.kind == "image"]
        recurring = sum(_margin(b) in repeated for b in images)
        flags = warnings[number] | warnings[0]
        topics = [key for key, pattern in TOPICS.items() if re.search(pattern, text, re.I)]
        titles, candidates = [], []
        for t in texts:
            compact = " ".join(t["text"].split())
            if REQUIREMENT.search(compact):
                candidates.append(t["id"])
            lines = [line.strip() for line in t["text"].splitlines() if line.strip()]
            for line in lines:
                if len(line) <= 100 and (HEAD.search(line) and (line.isupper() or
                        re.match(r"^(annexure|appendix|scope of work|technical specification|table of contents)", line, re.I))):
                    titles.append(line)
            if len(lines) > 1 and re.fullmatch(r"\d+\.", lines[0]) and lines[1].isupper():
                titles.append(lines[0] + " " + lines[1])
        regions = [b.location.geometry.region for b in images if b.location.geometry]
        dominant = any((r.right-r.left)*(r.bottom-r.top) >= .40 for r in regions)
        if images and (not text or "unreliable_text" in flags or (len(text) < 60 and dominant)):
            action = "OCR recommended"
        elif len(images) > recurring or flags & {"visual_review", "annotation_review", "hidden_text", "unreliable_text"}:
            action = "Inspect visuals"
        elif "reading_order_review" in flags:
            action = "Check reading order"
        elif any(b.kind == "diagram" for b in group):
            action = "Check layout"
        else:
            action = "Native text" if text else "Blank"
        pages.append(dict(page=number, titles=list(dict.fromkeys(titles))[:12], topics=topics,
                          blocks=texts, candidates=candidates, flags=sorted(flags), action=action,
                          images=len(images), recurring=recurring))
    return pages
