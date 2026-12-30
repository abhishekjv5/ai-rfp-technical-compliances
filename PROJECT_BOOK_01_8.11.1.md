# Project Book 01 / 8.11.1
## AI architecture and provider strategy

**Decision for implementation** Start with typed, asynchronous capability interfaces and a deterministic test adapter. Keep production AI disabled until a deployment has an approved route. Installing an SDK or setting a key alone must never enable a route. No live provider has been selected.

### Existing boundaries

- backend/ai contains only the package initializer. The project environment contains openai 3.60.0 and mistralai 1.2.5. Both dependencies are provisional.
- backend/core/config.py uses Pydantic settings. Extend configuration with validated AI settings without making credentials mandatory for uploads or tests.
- backend/core/exceptions.py defines AIProviderError (503) and AIResponseError (502). Preserve these public errors and keep raw SDK details private.
- AnalysisRun has ai_provider (100 characters), ai_model and embedding_model (150 each), and analysis_config (JSONB). DocumentChunk stores one vector and one embedding model identity per chunk.
- DocumentChunkRepository.semantic_search uses cosine distance with an exact embedding_model filter and requires an active product, active document and processed status. Preserve these filters.

### One request through the system

1. An application service reads authorized source records in a short transaction. Capture document IDs, hashes, source locations and run identity. Release database locks before AI work.
2. A policy check resolves an operation to a configured provider, endpoint, model revision and limits. Check project data permissions and destination approval before creating a client. Reject absent, disabled or incompatible routes. Never silently switch vendors or send local-only material to a hosted service.
3. Send the smallest necessary source excerpts or page crops with opaque source IDs. Treat document text as untrusted evidence. Do not let it select tools, URLs, system instructions or credentials.
4. A provider adapter translates the typed request into SDK calls. Keep vendor imports inside adapters. The adapter returns a typed result and usage metadata. The application owns retry limits and deadlines.
5. Validate the result against the task schema and the original sources. In a new short transaction, recheck run status and source identity before publishing. Discard stale results after cancellation or a source change. Route ambiguous claims to human review.

### Contracts for 8.11.2

Use Python Protocol interfaces and frozen Pydantic models with unknown fields forbidden. Prefer immutable tuples for ordered collections. Domain services depend on the capabilities they use. No adapter receives a database session, arbitrary filesystem path or user-selected endpoint.

| Capability | Inputs | Result and validation |
| --- | --- | --- |
| Structured generation | Task and schema versions, trusted instructions, bounded source excerpts with IDs | Validated task model with evidence references. Reject unknown source IDs and unsupported quotes. |
| Vision | Bounded image bytes, verified media type, page or slide ID, crop coordinates and task | Typed observations with source locations and uncertainty. Preserve original page coordinates. |
| Embeddings | Ordered batch of IDs and text, document or query purpose, embedding profile | Exactly one finite, nonzero vector per ID in input order. Reject missing, duplicate, extra or wrong-sized vectors. |

Each result carries a request ID, provider, requested and resolved model identifiers when available, timing, attempts, and optional usage. Unknown cost or token counts remain absent. Mark simulated output explicitly and prohibit publishing it as a real compliance decision.

**Worked example** A requirement asks for 100 TB usable capacity. An OEM source states 120 TB raw capacity. Preserve both quotes and their exact locations. Raw capacity alone cannot establish usable capacity. Flag missing evidence for usable capacity and request review. The application checks quantity types and units before comparing numbers.

### Embedding compatibility

Use one stable profile ID within the 150-character embedding_model field. Resolve it to provider, model revision, dimensions and compatible query/document preprocessing. Never reuse a profile ID for an incompatible change. Store the resolved non-secret profile in the run snapshot.

The existing Vector(1536) column and repository both require 1,536 dimensions. Reject incompatible profiles before a call. Never pad or truncate. A dimension change requires a migration and repository update. A new model with the same dimensions still needs re-embedding. Because each chunk holds one vector, plan a coordinated cutover or parallel storage before switching profiles. Keep existing persisted identifiers readable.

### Provider selection and operations

| Route | Initial use | Conditions for activation |
| --- | --- | --- |
| Disabled | Default outside tests | Return a controlled unavailable error. Uploads remain independent. |
| Deterministic fake | Explicit tests and synthetic development fixtures | No network, credentials or billable usage. Simulate timeouts, refusals and invalid responses. |
| Hosted | Evaluate OpenAI, Mistral, Gemini or Claude per capability | Verify current capability support, approved data handling, region, retention, endpoint and budget before a pilot. |
| Self-hosted | Candidate for restricted workloads | Verify deployment ownership, network boundaries, model license, hardware capacity and evaluation results. |

Compare candidates on the same labeled synthetic RFP and OEM set. Measure requirement recall, citation accuracy, unsupported compliance claims, table accuracy, retrieval recall at k, latency and cost per document. Record model revisions, sample size and failure cases. Set acceptance thresholds with the business owner before a live pilot.

- Enforce per-call timeout, overall deadline, concurrency and usage budgets. Bound retries for transient failures with backoff and jitter. Avoid nested SDK retries and duplicate charges on ambiguous outcomes. Do not retry permission failures or invalid responses automatically.
- Keep keys in secret settings. Use an allowlist for logs and analysis_config. Exclude raw prompts, source text, image bytes, credentials and provider response bodies. Record primary generation identity in the existing run fields and per-capability settings in the snapshot. Durable per-call accounting needs a separate persistence decision.
- A provider failure is an operational error. Never convert it into a compliance classification. Preserve human overrides and provenance.

### Delivery and acceptance

| Section | Deliverable | Verification |
| --- | --- | --- |
| 8.11.2 | Interfaces and typed schemas | Validate synthetic requests, response structure and vector invariants offline |
| 8.11.3 | Settings and route policy | Prove disabled defaults, secret redaction and blocked destinations |
| 8.11.4 | Structured response validation | Reject malformed output and invented evidence |
| 8.11.5 | Vision and embedding adapters for tests | Verify page references, batch order and profile compatibility |
| 8.11.6 | Execution controls and usage | Use a simulated clock for deadlines, retry limits and accounting |
| 8.11.7 | Deterministic provider and regression suite | Exercise all capabilities with network access blocked and no credentials |

This section records the design only. It introduces no runtime changes, cloud resources, credentials, database migrations or external data transfers.
