# ADR-0005 — Text-first extraction with provider adapters

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §5.4, §10; product rules 1–2

## Context

Invoices may be digital PDFs, scanned PDFs or images. PyMuPDF can extract embedded text cheaply;
OCR/vision is needed for scanned pages. AI extraction returns untrusted data that must conform to
a versioned schema. The model must never approve or act.

## Decision

Pipeline:

1. Validate the upload (type, magic bytes, size, page limit).
2. If PDF: extract embedded text with **PyMuPDF** in a worker thread. If the text is empty or
   below a quality threshold and the document is scanned, invoke the OCR adapter.
3. Send bounded content to an `InvoiceExtractionProvider` (initial implementation: OpenAI with
   structured output) using a versioned `InvoiceExtractionV1` Pydantic schema.
4. Validate the response with Pydantic; reject/normalize invalid output. Never invent missing
   values.
5. Persist an `extraction_run` and normalized invoice; run deterministic validation separately.

Safety:

- Document text is delimited and explicitly labelled as untrusted data.
- No tools, shell, SQL, arbitrary HTTP or database access for extraction models.
- Token, page, time and cost limits are enforced per request.
- Raw prompts/responses are not logged by default; retention is documented.
- Provider SDKs appear only inside `integrations/`, behind interfaces.

## Alternatives considered

1. **One vendor for OCR + extraction** — simpler, but couples the domain and limits provider
   choice; the plan requires adapters.
2. **Local Tesseract OCR** — no per-page cost, but adds a binary and accuracy/ops burden; can be
   added later behind the same interface.
3. **Regex/heuristic extraction only** — cheap but brittle and inconsistent with the AI-first
   showcase.

## Consequences

- Two failure classes: extraction failure (recoverable) and schema failure (recoverable, logged
  sanitized).
- Provider costs must be measured per page/document; no accuracy claim is made until the
  evaluation harness reports results.
- Tests mock both OCR and LLM; live calls are manual and budget-capped.

## Open questions

- Confirm OpenAI model and whether vision OCR is the initial OCR path (recommended: yes).
- Text-quality threshold for deciding to OCR a PDF.
- Data-processing/retention terms for the selected AI provider.
