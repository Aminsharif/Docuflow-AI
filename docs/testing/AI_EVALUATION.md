# AI Extraction Evaluation

- **Status:** Harness implemented; mock validation passing
- **Date:** 2026-12-11
- **Task:** Phase 5.5
- **Harness:** `apps/api/evaluation/`
- **Fixture version:** `1.0` (60 cases)

This harness measures extraction behavior against a versioned ground-truth fixture set. It does not
claim production accuracy. The committed result is a **mock validation run** and must not be quoted
as model accuracy.

## Fixtures

`apps/api/evaluation/fixtures/1.0/cases.json` contains 60 deterministic, fictional supplier
invoices. Each case has:

- `id`;
- `document_text`;
- `ground_truth` matching `InvoicePayloadV1`;
- tags (clean, missing field, prompt-injection text);
- `source: synthetic`.

Fixtures cover multiple vendors, currencies, tax rates, line-item counts, missing optional fields,
missing invoice numbers and prompt-injection text. No real customer data is present.

Regenerate deterministically:

```bash
cd apps/api
uv run python -m evaluation.generate_fixtures
```

## Providers

| Mode | Provider | Use |
|---|---|---|
| `mock` | `fixture-replay` | CI and harness verification |
| `openai` | `OpenAIInvoiceExtractionProvider` | Explicit live evaluation only |

The mock provider replays ground truth with deterministic mismatches on selected case numbers
(multiples of 17, 19 and 23). Those mismatches exist only to exercise the metric code.

Live mode requires `OPENAI_API_KEY` and `OPENAI_MODEL`. It is never run in CI and may incur provider
cost.

## Metrics

| Metric | Definition |
|---|---|
| Schema-valid rate | Successful `InvoiceExtractionV1` parses / cases |
| Field accuracy | Exact normalized scalar-field matches / scalar fields |
| Line-item field accuracy | Exact normalized line-item field matches / line-item fields |
| Line-item exact rate | Cases where every line item and field matches |
| Mean / p95 latency | Measured wall-clock extraction time per case |
| Estimated cost | Character-based token estimate at supplied prices |

Normalization strips surrounding whitespace, case-folds text, compares dates as ISO strings and
compares decimals numerically.

### Cost estimate

Cost is **not** a provider invoice or measured token count. The harness estimates:

```text
input_tokens  = ceil(input_chars / 4)
output_tokens = ceil(output_chars / 4)
cost = input_tokens/1000 * input_price + output_tokens/1000 * output_price
```

If no prices are supplied, `estimated_cost_usd` is `null`.

## Commands

Mock validation:

```bash
cd apps/api
uv run python -m evaluation.run \
  --provider mock \
  --input-usd-per-1k 0.001 \
  --output-usd-per-1k 0.002 \
  --output evaluation/results/2026-12-11-mock-validation.json
```

Live evaluation:

```bash
cd apps/api
OPENAI_API_KEY=... OPENAI_MODEL=... \
uv run python -m evaluation.run \
  --provider openai \
  --input-usd-per-1k <supplied-price> \
  --output-usd-per-1k <supplied-price> \
  --output evaluation/results/<date>-openai-<model>.json
```

CI step:

```bash
uv run python -m evaluation.run \
  --provider mock \
  --assert-schema-valid-rate 1.0 \
  --assert-field-accuracy 0.95 \
  --output "$RUNNER_TEMP/ai-evaluation-mock.json"
```

## Versioned results

Results include:

- `harness_version`
- `fixture_version`
- `mode`
- provider/model
- timestamp
- aggregate metrics
- per-field accuracy
- per-case outcomes and latency
- limitations

Committed result: `apps/api/evaluation/results/2026-12-11-mock-validation.json`.

Mock run at implementation time:

```text
mode=mock cases=60
schema_valid=1.0000
field_accuracy=0.9940
line_item_field_accuracy=0.9960
line_item_exact=0.9500
mean_latency_ms=0.092
estimated_cost_usd=0.034646
```

These numbers describe the **fixture replay provider**, not OpenAI or any production model.

## Limitations

- Text-only evaluation; no OCR/image/PDF quality measurement.
- Fixture set is synthetic and English-oriented.
- No human correction-rate measurement.
- No validation precision/recall labels yet.
- Cost is estimated from characters, not provider usage.
- Live mode is manual and not part of CI.
- Results are not a benchmark, certification or production accuracy claim.
