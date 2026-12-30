# Project Book 01 / 8.10.1
## Document validation review and ingestion design

21 December 2026 | Current implementation reviewed, proposed changes pending

### Current upload path

Both services validate bytes before taking a parent lock. They check parent
state and duplicate hashes under the lock, save the original and record its
metadata. Keep that transaction short. Processing must start after commit.
The original bytes and SHA-256 remain the reference for every derived result.

| Where to look | Responsibility |
| --- | --- |
| backend/services/file_validation_service.py | SUPPORTED_TYPES, filename and size limits, content checks and digest |
| backend/schemas/file.py | ValidatedFile.file_type restricts validation output |
| backend/schemas/rfp_document.py | RFPFileType restricts API data |
| backend/services/file_storage_service.py | Permitted stored extensions |
| backend/services/rfp_document_service.py | Validation near line 356, save near 407, MIME lookup near 740 |
| backend/services/oem_document_service.py | Validation near line 436, save near 484, MIME lookup near 1078 |

PDF validation uses pymupdf. The deprecated fitz imports are in the OEM
service and recovery integration tests. Office validation checks archive
paths, exact duplicate names, encryption, entry and expansion limits,
compression ratios, required package parts, VBA project names and CRC.
Review equivalent paths before extending ZIP support. The duplicate check
uses original names even though path checks normalize separators.
These checks do not establish malware safety.

### 8.10.2 / Unify format policy

Keep PDF, DOCX and XLSX as the only enabled types for this step.
Define one shared typed file type and immutable mapping to canonical MIME
types in a dependency-free module. Preserve existing serialized strings.
Derive storage membership and both download lookups from the mapping.
Require a content validator for every enabled type and reject unknown
types before storage. Keep upload eligibility separate from the ability
to download existing files if a format is later retired.

Test equality of schema values, mapping keys and validator dispatch.
For each format exercise both services with synthetic bytes through upload,
metadata, storage and byte-identical download. Verify MIME, hash and size.
Reject mismatched extensions, malformed containers, encrypted inputs,
oversized files and unsafe names without leaving rows or files.
Retain existing rollback, duplicate and concurrency tests.

### Processing contract for subsequent sections

1. Pass category, document ID and expected hash to a worker after commit.
   Claim work in a short transaction. Verify stored bytes before parsing.
2. Parse outside database locks in an isolated worker with bounded time,
   memory, pages, decoded pixels, expanded bytes and output size. Disable
   network access and external resource loading. Treat text as untrusted.
3. Choose extraction per page or region. Keep native text and cells where
   reliable, route scans to OCR and flag complex layouts for visual review.
   A mixed PDF can require all three. Record unsupported or unreadable
   regions explicitly so missing content cannot imply compliance.
4. Validate the result and publish only if the source hash and processing
   attempt still match. Use a short transaction for completion or a safe
   failure code. Define attempt identity and retry handling before workers
   ship. Keep partial results out of retrieval.

| Proposed normalized record | Required information |
| --- | --- |
| Document | Category, UUID, source hash, format, parser and version, configuration revision, warnings |
| Block | Stable ID within result, reading order, kind, text or structured cells, extraction method, uncertainty where available |
| Location | Page or slide starting at 1, sheet and A1 range, or section and paragraph as applicable |
| Region | Optional bounding box with units, origin, page dimensions and rotation |
| Table | Headers, merged spans, original values and units, per-cell references |

For example, preserve Sheet1!C7 with original text "10 Gbps" alongside
any normalized value. Keep links from later chunks to the source blocks.
Do not invent page numbers for reflowable documents.

### Proposed rollout

- Start with UTF-8 TXT and CSV. Bound lines, rows, columns and field lengths.
  Reject binary input and ambiguous decoding. Preserve quoted multiline
  cells and treat formulas as inert text through export.
- Add PPTX with package validation and slide references. Add images and
  multipage TIFF with decoded pixel and frame limits once OCR is available.
- Defer HTML, email, standalone archives and legacy Office until isolated
  parsing, scanning, attachment limits and nested expansion budgets exist.

Enable each format only after round-trip and rejection tests pass and the
processing capability is explicit. No provider, external transfer, migration
or new upload format is enabled by this review.
