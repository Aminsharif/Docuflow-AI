# Text Extraction

Phase 2.5 adds the text-first extraction stage. Digital PDFs are read with PyMuPDF; scanned
documents are detected so the OCR adapter (task 2.6) can handle them.

## Contract

`app/extraction/base.py`:

```python
class DocumentTextExtractor(Protocol):
    async def extract(data: bytes) -> ExtractedText

@dataclass(frozen=True)
class ExtractedText:
    pages: tuple[PageText, ...]   # 1-based page numbers
    page_count: int
    char_count: int
    is_likely_scanned: bool

    @property
    def text(self) -> str: ...
```

`ExtractionError` carries a stable `code`, safe message and a `retryable` flag for future worker
classification.

## PyMuPDF implementation

`PyMuPDFTextExtractor`:

1. Requires the `%PDF-` signature.
2. Opens the PDF from bytes inside an `anyio.to_thread` worker.
3. Rejects encrypted PDFs.
4. Enforces `MAX_PAGES` before extraction.
5. Extracts `page.get_text("text")` per page, normalizing line endings.
6. Enforces `MAX_EXTRACTED_TEXT_CHARS` cumulatively.
7. Marks the result `is_likely_scanned` when the total stripped text is below
   `PDF_MIN_TEXT_CHARS` (default 20).
8. Always closes the document, including on failure.

No OCR or LLM calls happen here.

## Error codes

| Code | Meaning | Retryable |
|---|---|---|
| `invalid_pdf` | Missing signature, corrupt body, no pages | No |
| `encrypted_pdf` | Password-protected PDF | No |
| `page_limit_exceeded` | More pages than `MAX_PAGES` | No |
| `text_limit_exceeded` | More characters than `MAX_EXTRACTED_TEXT_CHARS` | No |

Worker mapping lives in `app/services/processing.py` (task 2.8).

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `MAX_PAGES` | 25 | 1–100 |
| `MAX_EXTRACTED_TEXT_CHARS` | 200,000 | 1–2,000,000 |
| `PDF_MIN_TEXT_CHARS` | 20 | Scanned-detection threshold |

## Security

- PDFs are treated as untrusted input; parsing runs in a worker thread rather than the event loop.
- Parser isolation/sandboxing and malware scanning are not implemented yet (Phase 5).
- Text is not logged or persisted by this stage.
- PyMuPDF licensing (AGPL/commercial) must be reviewed before commercialization.

## Persistence

`ExtractionPersistenceService` writes run and invoice data:

1. `start_run(document_id, provider, model, schema_version, page_count)` creates a `running` run.
2. `complete_run(run, InvoiceExtractionV1)` updates the run to `succeeded` and upserts one
   `invoices` row per document:
   - first completion creates it at `version=1`; re-extraction increments the version;
   - all fields map to nullable columns; money uses `NUMERIC(18,4)`, quantities/rates
     `NUMERIC(18,6)`;
   - line items are replaced atomically at positions 1..n;
   - `extraction_run_id` points to the producing run.
3. `fail_run(run, code, message)` records a sanitized failure and leaves any prior invoice intact.
4. `get_invoice(document_id)` returns the normalized invoice.

**Raw provider output is not stored.** `extraction_runs.raw_result_reference` is reserved for a
future opt-in private-storage reference governed by the retention policy. Do not store prompts,
document text or raw AI responses in the database.

Run + invoice completion is one transaction; on failure it rolls back and the caller can mark the
run failed. Reprocessing keeps extraction history in `extraction_runs` while the invoice holds the
latest normalized values.

## Orchestration

`DocumentProcessingService.process(document_id)` implements the worker handler:

1. Loads the document; a missing document is a permanent failure.
2. Skips work when an invoice already exists and the document is already in a review or later
   state (idempotent re-delivery).
3. Moves `uploaded`/`failed` through `queued` to `processing`.
4. Reads the private object, extracts embedded PDF text, and falls back to OCR when the PDF looks
   scanned or the input is an image.
5. Starts an extraction run, calls the provider, moves the document to `review_required` and
   persists run + invoice together.
6. On failure, records a sanitized run error (when a run exists), moves the document to `failed`,
   and classifies the error as retryable or permanent. Retryable errors are re-raised so the queue
   applies backoff; permanent errors raise `PermanentJobError`.

Provider adapters are chosen by `build_extract_invoice_handler`; missing credentials leave the
provider unconfigured rather than crashing the worker. `POST /documents/{id}/process` and
`/retry` enqueue the same job from the API.

## Tests

`apps/api/tests/test_pdf_extraction.py` uses generated fictional PDFs:

- two-page digital PDF with per-page text and page numbers;
- blank PDF flagged as likely scanned;
- encrypted PDF rejected;
- corrupt and non-PDF bytes rejected;
- page and text limits;
- unicode text preservation.

`apps/api/tests/test_processing.py` covers orchestration with fake text/OCR/providers: success,
OCR fallback, retryable failure then retry, permanent failures, invalid payloads, idempotency and
queue retry. `test_processing_routes.py` covers upload queueing, the process/retry endpoints,
permissions and wrong-state `409`s.

## Not implemented yet

- Validation rules and human review.
- Retention jobs for raw-output references (never populated today).
- AI evaluation and confidence calibration.
- Heartbeats during long provider calls; the queue reclaims expired leases after
  `JOB_LEASE_SECONDS` and handlers must stay idempotent.
