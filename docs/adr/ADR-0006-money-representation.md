# ADR-0006 — Money representation and rounding

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §5.4, §5.5, §8; engineering rules

## Context

Invoice totals, tax, discounts, quantities and unit prices require exact arithmetic. Binary
floating point is forbidden. The product is international, so currency minor units vary (e.g.
JPY 0, USD 2, KWD 3). Comparisons need tolerance to accommodate supplier rounding.

## Decision

- Store monetary values as `NUMERIC(18,4)`; quantities/rates as `NUMERIC(18,6)`.
- Use Python `Decimal` everywhere in domain and validation code.
- Serialize decimals as **strings** in JSON (never JSON numbers) for exactness.
- Parse provider output conservatively: strip separators only when unambiguous; reject instead
  of guessing when the decimal convention is unclear.
- Validation compares with a configurable absolute tolerance per currency (default `0.01`),
  not a global float epsilon.
- Rounding uses `ROUND_HALF_UP` only at explicit presentation boundaries; internal comparisons use
  the stored precision.
- Currency is an ISO 4217 code validated against an allowlist; mixed currencies within one
  invoice are an error.

## Alternatives considered

1. **Integer minor units** — exact, but requires currency-aware conversion everywhere and
   complicates partial/rounded rates; `Decimal` + `NUMERIC` is simpler and sufficient.
2. **Floats with rounding** — rejected: silent precision loss.
3. **Store formatted display strings** — loses arithmetic capability.

## Consequences

- Database and Python agree on precision; no float casts allowed in financial paths.
- Frontend parses strings for display and edits; it never performs authoritative arithmetic.
- Tests must cover repeating decimals (e.g. 1/3 quantities), zero-decimal currencies and
  tolerance boundaries.

## Open questions

- Whether to persist the currency's minor-unit exponent in organization settings (recommended:
  derive from ISO 4217 table plus an override).
- Default tolerance per currency vs per organization policy.
