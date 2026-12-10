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

Worker/API mapping and persistence arrive with extraction orchestration.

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

## Tests

`apps/api/tests/test_pdf_extraction.py` uses generated fictional PDFs:

- two-page digital PDF with per-page text and page numbers;
- blank PDF flagged as likely scanned;
- encrypted PDF rejected;
- corrupt and non-PDF bytes rejected;
- page and text limits;
- unicode text preservation.

## Not implemented yet

- Wiring into the worker/document pipeline (task 2.8).
- Persisting extraction runs/invoices (task 2.7).
- OCR for scanned pages is implemented as an adapter but not yet orchestrated; see
  [`AI_EXTRACTION.md`](AI_EXTRACTION.md).
- AI schema validation is implemented, but evaluation and confidence calibration are not.
