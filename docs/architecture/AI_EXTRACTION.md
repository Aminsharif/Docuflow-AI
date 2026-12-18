# AI and OCR Extraction

Phase 2.6 adds provider adapters and a versioned invoice schema. Extraction output is untrusted
data that is validated locally; no model output is trusted or approved automatically.

## Versioned schema

`InvoiceExtractionV1` is defined in `app/extraction/schemas.py`:

- `document_type`: `invoice | credit_note | unknown`
- `vendor`: `name`, `address`, `tax_id`
- invoice number, dates, purchase order, currency, payment terms
- `subtotal`, `discount_total`, `tax_total`, `total`
- line items with description, quantity, unit price, tax rate and line total
- `extraction_metadata`: provider, model, schema version, processed timestamp, page count

Numeric fields parse to `Decimal` from strings, integers or JSON numbers (via `str(value)`), and
non-finite values are rejected. Money is never stored as binary floating point. Currency codes are
normalized to uppercase ISO-4217 shape; dates are parsed as ISO dates. Unknown fields are
rejected (`extra="forbid"`).

The provider is asked for `InvoicePayloadV1`; the adapter adds metadata after local validation.

## OCR adapter

`OpenAIVisionOCRProvider`:

- accepts a PDF, PNG or JPEG;
- renders PDF pages to PNG with PyMuPDF at `OCR_RENDER_DPI` (default 150);
- enforces `MAX_PAGES` and rejects encrypted/corrupt PDFs;
- sends one image per request (one request per page) with a transcription-only system prompt;
- returns `OCRResult` with page-numbered text and provider/model metadata.

One request per page is deliberate for page mapping but increases cost; batching can be revisited
with measured usage.

## Structured extraction adapter

`OpenAIInvoiceExtractionProvider`:

- requires `OPENAI_API_KEY` and `OPENAI_MODEL`; otherwise `ProviderNotConfiguredError`;
- rejects empty text and text above `MAX_EXTRACTED_TEXT_CHARS`;
- sends extracted text (not the original file) with a system prompt that states the document is
  **untrusted data**, instructs the model to ignore embedded instructions, forbids approval and
  tool use, and requires `null` for missing values;
- wraps text in `<document_text>` delimiters;
- requests JSON via `response_format` (`json_schema`, strict disabled) and validates the response
  with Pydantic locally;
- adds `ExtractionMetadataV1` with provider/model/schema/page count.

The extraction request contains no tools, shell, SQL or arbitrary network capability.

## HTTP client and errors

`OpenAIHTTPClient` uses `httpx` directly against the configured base URL, with a timeout from
`AI_TIMEOUT_SECONDS`. It never logs request/response bodies or API keys.

| Code | Retryable |
|---|---|
| `provider_not_configured` | No |
| `provider_timeout` | Yes |
| `provider_unavailable` (transport, 429, 5xx) | Yes |
| `provider_rejected_request` (4xx) | No |
| `invalid_provider_response` | No |
| `empty_document` | No |
| `input_too_large` | No |
| `unsupported_document` / `invalid_document` | No |
| `page_limit_exceeded` | No |

No live API call was made in this environment; adapters are tested with `httpx.MockTransport`.

## Configuration

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Server-side only; never returned or logged |
| `OPENAI_MODEL` | Required when a provider is used |
| `OPENAI_BASE_URL` | Defaults to `https://api.openai.com/v1` |
| `AI_TIMEOUT_SECONDS` | HTTP timeout |
| `OCR_RENDER_DPI` | PDF page render resolution (1–300) |
| `MAX_PAGES` / `MAX_EXTRACTED_TEXT_CHARS` | Input bounds |

## Tests

`tests/test_invoice_schema.py` covers decimal/date/currency normalization, nulls, unknown fields
and non-finite rejection. `tests/test_ai_providers.py` covers successful extraction and metadata,
prompt-injection wrapping, malformed/schema-mismatched output, HTTP retry classification,
timeouts, missing configuration, input/empty limits, OCR image payloads, unsupported types and
PDF page limits. All provider tests use mocked transports.

## Not implemented yet

- Provider confidence/evidence fields, live-provider evaluations and cost metering.
- A verified live-provider run and prompt/model tuning.
- OCR batching, image dimension limits, malware scanning.
- Provider-level heartbeats and cost caps during long calls; the job queue handles its own lease
  renewal.
