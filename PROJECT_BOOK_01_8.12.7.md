# Project Book 01 / 8.12.7
## Workspace reconciliation and TXT/CSV acceptance

22 December 2026

The working tree already includes implementations beyond the last handover.
Preserve these components. The local main branch has no baseline commit.
Review generated reports, logs, uploads and other untracked files before staging.

| Roadmap | Observed implementation | Decision |
| --- | --- | --- |
| 8.12.1 to 8.12.6 | Typed evidence and PDF, Word, Excel and PowerPoint readers | Retain the existing readers. Grouped slide text is preserved with layout review. |
| 8.12.7 | text_parser.py and shared upload validation | Accepted for native TXT and CSV extraction in both categories. |
| 8.12.8 | image_parser.py and optional LocalOCR | Partial. The default worker has no OCR engine. PDF scans are flagged only. |
| 8.12.9 | Per-reader issue codes and completion states | Partial. Quality calibration, region routing and review resolution remain open. |
| 8.12.10 | Parsing service, database queue, isolated Docker reader and tests | Core paths exist. Full acceptance awaits OCR, routing and review cases. |
| Later work | Local Streamlit console, preview and collection_search.py | Literal substring search over complete results. Semantic retrieval, reranking, authorization and production API work remain separate. |

### Native text acceptance

The TXT reader preserves decoded content, whitespace and physical line spans. The
CSV reader preserves logical records, quoted line breaks, empty fields, leading
zeros and numeric spelling. A CSV block is one record, so its cell row is 1.
Use the record and column fields in its source location to cite a value.

Added tests/integration/test_isolated_reader_formats.py. The opt-in tests call
the network-disabled native reader using synthetic inputs. Four tests verify
TXT and CSV evidence for RFP and OEM. The fifth verifies that a PNG awaiting
OCR cannot supply a published reference.

With RUN_PARSER_DOCKER_TEST=1 and POSTGRES_DB=rfpdb_test, 82 focused tests
passed in 16.40 seconds with one AnyIO deprecation warning. The selection
included the new module and unit suites for text, images, document parsing,
the queue, worker and console. All ten test tables were empty before and after.
The prior full suite recorded 1,847 passes before these five tests were added.

### Next implementation boundary

No Tesseract executable was found on the Windows PATH, at the usual Program
Files location or in the native reader image. LocalOCR supports English TSV
output with word coordinates. It must be supplied explicitly. The container
entry point currently calls parse_document without an OCR adapter. Image OCR
output always requires review. PDF parsing currently makes no OCR calls.

The queue stores a payload only for complete results. Partial output becomes a
review_required status without the extracted words or issue locations. A
reviewer cannot inspect or approve these observations through the current
preview. Keep partial results outside evidence search. Design a separate
authorized review path with source hash and attempt checks.

Next, evaluate an opt-in isolated OCR reader using synthetic scans with known
text, quantities, units and coordinates. Preserve the native default and test
engine absence, language availability, timeouts, multipage ordering and mixed
PDF regions. Measure real OCR output before setting acceptance thresholds.
No live AI route or credential is needed for this evaluation.
