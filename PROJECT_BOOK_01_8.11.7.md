# Project Book 01 / 8.11.7
## Offline AI foundation acceptance

Accepted for offline development. All three adapters in backend/ai/offline.py
run through AIExecutor. No live provider has been approved or evaluated.

### Acceptance evidence

The 14 tests in tests/unit/test_ai_acceptance.py use synthetic fixtures.
They temporarily remove AI and API key environment variables and guard
Python socket connect, connect_ex, sendto and getaddrinfo during the tests.
These guards are local to the tests and do not provide OS network isolation.

A synthetic slide observation supplies a source for structured generation.
The reply passes through the JSON parser and evidence checks before its
quotation is embedded. All three results are marked simulated and rejected
by require_live(). Callers must invoke this guard before publishing.

Generation replays only for matching task, versions, instructions, ordered
sources and output class. A fresh request ID is permitted. Invalid replies
fail without retries. A confirmed unbilled rejection can be retried.

Full backend suite with branch coverage recorded 1,667 passes in 47.28 seconds,
97% rounded overall coverage and 100% for offline.py. The two existing warnings
concern AnyIO and the deprecated fitz import. All nine rfpdb_test tables were
empty before and after the suite.

### Remaining work

The fixtures supply predetermined observations and JSON. Generated test
vectors have no semantic meaning. This run establishes workflow behavior.
OCR quality, semantic retrieval and factual accuracy require separate evaluation.
Execution budgets remain process-local. Production integration requires trusted
project permissions, approved routes, adapter-specific error handling and
usage reconciliation. Keep external AI disabled until approval.

Next, define normalized parsing results and provenance for native documents
and scanned pages in Section 8.12. Use synthetic inputs for development.
