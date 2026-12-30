# Project Book 01 / 8.12.1
## Document parsing architecture and technology selection

Use local native readers first. Route individual pages or regions to OCR or visual review when the native representation loses information. Keep source files immutable. This is a design decision for implementation, with no runtime or database changes.

### Reader selection and evidence

| Format | Initial reader | Evidence to retain and cases to flag |
| --- | --- | --- |
| PDF | PyMuPDF | Page, text blocks, bounding boxes, rotation and reading order. Flag scanned areas, overlapping text, columns and ambiguous tables. |
| DOCX | python-docx | Ordered paragraphs and tables, section, heading path, row and cell, merged spans. Track headers and footers separately. Flag unsupported drawings. No inferred printed page numbers. |
| XLSX | openpyxl | Sheet name, A1 address or range, value, type, number format, formula and merge origin. Record hidden state. Never evaluate formulas or follow links. Treat cached results as potentially stale. |
| PPTX | python-pptx | Slide number, shape ID, geometry, paragraph and cell coordinates. Keep notes distinct from visible text. Flag charts and grouped diagrams for review. |
| TXT | UTF-8 with optional BOM | Original line span and exact text. Keep normalized search text separate. |
| CSV | Python csv with the upload dialect | Logical record, column and physical line span. Preserve quoted line breaks, empty cells and leading zeros. |
| PNG, JPEG, TIFF | Pillow and a local OCR adapter | One image or one TIFF frame per page. Preserve pixel dimensions, orientation and transforms back to the source. |

Prefer direct readers over flattening to Markdown because downstream evidence needs stable cell and region addresses. Evaluate layout tools on a labeled sample if direct readers lose table structure. Do not install another parsing stack before measuring that gap.

### Processing boundary

1. After upload commits, submit category, document UUID, expected SHA-256 and parser/configuration revision. Claim a unique attempt in a short transaction. Design attempt persistence and cancellation before enabling background work.
2. Read through storage, verify byte count and digest, and select an allowlisted reader. A worker receives bytes and metadata. It never receives provider secrets or a database session. Keep native extraction outside database locks.
3. Run in a restricted process with network access disabled. Carry forward existing upload, archive and image limits. Also enforce time, memory, rendered pixels, page, cell and output budgets. Count actual cells and cap worksheet extents before iterating. Report a limit breach explicitly and stop.
4. Emit typed blocks in deterministic order. Record skipped parts, unsupported content and quality signals per location. A coordinator routes only authorized excerpts or regions to any later AI adapter. Treat all source content as untrusted.
5. Recheck attempt, cancellation and source digest before publishing. Keep partial results out of retrieval. A failed parse cannot establish missing product evidence. Avoid writing raw content to logs.

### Routing and fallback

- Preserve reliable native text. On mixed pages keep native regions and OCR only uncovered visual content. Deduplicate overlapping representations while retaining both origins for review.
- An empty text layer alone cannot distinguish a blank page from a scan. Check rendered content before recording a blank page. Flag unresolved regions when rendering is unavailable.
- Start with local Tesseract as the OCR evaluation candidate. Its [TSV output](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html) provides word positions and confidence. Record engine version, language data, render scale and preprocessing. Preserve raw confidence separately from any calibrated score.
- If OCR or language data is missing, mark affected regions pending review with a reason. Never silently skip scans or send them to a hosted service. Complex diagrams and ambiguous table relationships go to review until approved vision processing exists.
- Example: a PDF with a native cover, scanned specification table and blank final page should retain page 1 text, route page 2 for OCR and table review, and record verified page 3 as blank. A pending page 2 prevents complete publication.

### Schema handoff for 8.12.2

Define frozen Pydantic records in backend/schemas for the document, ordered blocks, format-specific locations, table cells and issues. Require a source hash, document category and UUID, parser and configuration versions, unique block IDs, extraction method and explicit completion state. Distinguish native text, OCR text and model interpretations.

Use one-based page, slide, frame, line and record numbers. Normalize visual regions to the top-left original page space used by backend.ai.contracts.Region. Retain original units, dimensions and transform metadata. Define offsets on original text as zero-based Unicode code points with exclusive end positions.

Requirement and DocumentChunk already have page_number, section_reference and JSONB source_reference. Store a versioned locator there when downstream records are created. Example: preserve Sheet1!C7, original text "100 TB usable" and source block ID alongside a future normalized quantity. Do not insert extracted blocks directly as requirements or chunks. Durable parsed artifact storage and attempt tracking remain separate decisions.

### Verification and release gates

Five synthetic, in-memory checks passed in the existing environment. PyMuPDF 2.2 read text and an empty text layer, python-docx 1.1.2 preserved paragraph/table sequence, openpyxl 3.1.5 read an address and formula type, python-pptx 1.0.2 recovered a slide title, and Pillow 12.3.0 decoded a second TIFF frame. These are reader smoke checks only.

Tesseract was absent from PATH and the usual Program Files location. No OCR accuracy or runtime claim is established. Before accepting OCR, benchmark synthetic scans with known text, units, rotated pages, mixed layouts and merged tables. Measure character error, exact numeric and unit recovery, cell attribution, unresolved regions, runtime and peak memory. Establish thresholds before any live pilot.

For each reader test stable ordering, source round trips, unsupported content, corrupt input, budget exhaustion and repeatability. For integration test stale attempt rejection, cancellation, cleanup and exclusion of partial results from search.
