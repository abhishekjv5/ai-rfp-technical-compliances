# Running the document parsing worker

Run from the repository root with the project Python environment active. Docker must be running in Linux container mode on the host with access to the upload directory. The coordinator uses the same database and storage settings as the upload services.

1. Build the reader with `docker build -f Parser.Dockerfile -t rfp-parser:native-v1 .`.
2. Check the target database and migration history with `python -m alembic current`. Apply the queue migration with `python -m alembic upgrade 6bf87c21a902` from its parent `d1755d1a75f7`.
3. Run `python -m backend.parsing_worker` under a process supervisor. Use `--once` to attempt a single queued job and exit.
4. Set `PARSING_AUTO_QUEUE=true` in the upload service environment and restart that service. The default is false. Each new upload stages one job in the upload transaction. A rollback discards both database rows. Existing uploads are unchanged.

The worker checks for a local image before claiming a job. It passes metadata and bytes over standard input to a disposable container with no network, host mounts or database credentials. The database values inside the image are placeholders required by shared configuration. The container runs as a non-root user with a read-only filesystem, 64 MiB temporary space, 1 GiB memory, one CPU and a 90-second reader alarm. Only complete results are stored. Scans remain pending review.

Monitor parsing_jobs by id, status, started_at, finished_at and error_code. Avoid selecting result in routine logs. Parsing status is independent of document lifecycle status. If a worker dies, confirm it has stopped, cancel the running attempt with ParsingQueue.cancel(id), then call enqueue(category, document_id, expected_hash) to retry. Cancellation prevents publication and does not interrupt a container already running. To pause new submissions, disable PARSING_AUTO_QUEUE and restart the upload service.

For the nine synthetic upload cases, build both reader images and set POSTGRES_DB=rfpdb_test, RUN_PARSER_DOCKER_TEST=1 and RUN_OCR_DOCKER_TEST=1 in the test process. Run `python -m pytest tests/integration/test_isolated_parsing.py`. The test fixture verifies database identity and rolls back its temporary schema. See [Section 8.12.10](PROJECT_BOOK_01_8.12.10.md) for the acceptance scope.

## Section 8.12.8 / On-demand English OCR review

Build the optional image from the project root with
`docker build --target ocr -f Parser.Dockerfile -t rfp-parser:ocr-v1 .`.
The normal worker still uses the native image. After parsing a PDF, PNG,
JPEG or TIFF marked Needs review, choose **Review OCR** in the local
single-operator console. This runs a temporary, network-disabled reader.
It checks the collection, latest partial job and source integrity before
and after processing. No source folder, database credentials or provider
keys are passed to the container.

The table shows Tesseract words, raw confidence and normalized boxes.
Check quantities and units against the original. Mixed PDF pages are
rendered as a whole and can repeat native text. An image on a PDF page
triggers review even when it is decorative. The reader uses English and
a maximum PDF render edge of 3,000 pixels. The worker timeout still applies.
Closing the dialog leaves no approved result. Review does not change job
status, provide an approval workflow or add content to evidence search.

Run real synthetic recognition tests with RUN_OCR_DOCKER_TEST=1 and
POSTGRES_DB=rfpdb_test using the project Python environment and
`python -m pytest tests/integration/test_isolated_ocr.py`. The generated
examples exercise PNG, two TIFF frames and a PDF containing a native cover
and a scanned page. These checks do not estimate real document accuracy.

## Proposed AI integration sequence

8.12.9 assesses quality and routes uncertain regions. 8.12.10 verifies
the combined pipeline. Then pilot an approved provider on synthetic inputs
before 8.13 multimodal analysis. Credentials belong in local secret settings.
Use 8.14 for evidence-preserving chunks, 8.15 for requirement extraction,
8.16 for real document and query embeddings, 8.17 for hybrid retrieval and
reranking, and Chapter 9 for grounded compliance generation. Hosted calls
require approved routes, data permissions and a budget.
