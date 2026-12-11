# ADR-0010 — Public demo isolation and safety

- **Status:** Accepted (2026-12-09)
- **Date:** 2026-12-09
- **Related:** Master plan §13; product rule 9

## Context

The public demo must showcase the real workflow without becoming an abuse vector or triggering
real business actions. The plan requires fictional invoices, session isolation, quotas, short
retention and sandbox-only integrations.

## Decision

- Demo users operate in a dedicated **demo data namespace** (a demo organization flagged
  `is_demo`), never in a real organization.
- A `demo_sessions` table stores a hashed token, expiry (initial 60 minutes), quota counters and
  status. The demo cookie cannot access admin routes or real org resources.
- Release 1 demo uses **three prepared fictional invoices** (clean, missing required field,
  arithmetic discrepancy). Arbitrary public uploads are disabled until malware scanning, cost
  controls and abuse monitoring exist.
- Demo integrations are sandbox-only and visibly labelled "simulated". No real email, payment,
  accounting write or arbitrary user-supplied webhook is called.
- Scheduled cleanup expires sessions and deletes associated database rows and stored objects.
- Demo analytics collect only aggregate, non-personal counters.
- The demo UI never displays fake customer logos, revenue or accuracy claims.

## Alternatives considered

1. **Live demo tenant with real uploads** — compelling, but risky and explicitly deferred by the
   plan.
2. **Static screenshots/video only** — safe but does not demonstrate real processing.
3. **Separate demo deployment with a separate database** — stronger isolation, but doubles
   operations; the namespace + quotas approach is sufficient for Release 1.

## Consequences

- Demo code paths must be tested for isolation and expiry.
- AI cost per demo session is bounded by prepared fixtures (and cached results where policy
  allows).
- Cleanup failures must alert; orphaned demo objects are a privacy/cost issue.

## Open questions

- Live processing vs prepared fixtures: **resolved for Release 1** — all three fixtures are
  pre-seeded to bound AI cost; live extraction remains a future opt-in.
- Retention: **resolved** — 60 minutes by default, followed by worker cleanup.
- Sign-up: **resolved** — anonymous demo session, no registration required.
