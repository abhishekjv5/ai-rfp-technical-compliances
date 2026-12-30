# Project Book 01 / 8.12.10
## Parsing integration acceptance

22 December 2026. Accepted for local development with synthetic documents.

The full suite ran with RUN_PARSER_DOCKER_TEST=1 and RUN_OCR_DOCKER_TEST=1
against rfpdb_test. It recorded 1,880 passes in 95.04 seconds, 94% rounded
backend coverage and two existing warnings from AnyIO and fitz. All ten
application tables were empty before and after the run. No parser test
schemas remained. No live AI provider or customer content was used.

### End-to-end checks

The nine cases in tests/integration/test_isolated_parsing.py use real upload
services, temporary files, PostgreSQL savepoints and the local Docker readers.

| Collection | Inputs | Checks |
| --- | --- | --- |
| RFP | PDF, XLSX, TXT | Automatic queueing, complete preview, literal search, matching page, cell or line references |
| OEM | DOCX, PPTX, CSV | Same flow with Word table, slide and CSV cell references |
| RFP | PNG, TIFF | OCR pending, temporary English recognition, no published result |
| OEM | JPEG | OCR pending, temporary English recognition, no published result |

All six native cases verify collection boundaries, replace the current job
with a retry and verify that cancellation does not restore stale search hits.
The three raster cases verify recognition of "Capacity 500 TB" and confirm
that a partial result cannot generate an evidence reference. Separate OCR
tests cover multiple TIFF frames and a scanned PDF page after a native cover.

### Scope and next decision

Each format has one representative upload route here. Other tests exercise
both categories and all eleven extensions. The queue runs in the test process
with isolated readers. Concurrent production workers, operational scale and
OCR accuracy on real vendor documents remain unverified. Review is temporary.
The score threshold is provisional. Search is literal and human approval is
not persisted.

For 8.12.11, select an approved provider, model, destination and cost limit
before live evaluation on synthetic inputs. Keep hosted access disabled until
then. Real embeddings, hybrid retrieval and grounded generation remain later
milestones.
