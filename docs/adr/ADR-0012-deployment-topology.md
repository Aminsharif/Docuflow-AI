# ADR-0012 — Deployment topology and infrastructure gate

- **Status:** Accepted (2026-12-09)
- **Date:** 2026-12-09
- **Related:** Master plan §16, §17

## Context

The master plan describes an existing VPS with roughly 1 vCPU, 1.9 GB RAM and 30 GB disk that
already runs Nginx, n8n, PostgreSQL and other services. It states this is too constrained for a
reliable deployment of web, API, worker and database, and forbids blind deployment.

Local development has Docker CLI 29.6.2 but the daemon was not running at audit time. Production
credentials, DNS and TLS are not configured.

## Decision

- **Phase 1–5:** local development only. No staging or production deployment.
- **Phase 6:** deploy to a **separate staging host** with at least 2 vCPU / 4 GB RAM, after
  explicit approval of host, DNS, TLS, object storage and AI credentials.
- Topology: Docker Compose running web, API, worker and PostgreSQL (or a managed PostgreSQL),
  with Nginx as TLS reverse proxy; internal ports bound to the private network/localhost.
- Container images are multi-stage, non-root, pinned by digest/tag, with healthchecks.
- The existing underpowered VPS is not used for the full stack unless the human explicitly
  accepts measured risk; n8n can remain external.
- No production data is copied to staging; staging uses fictional data.
- Rollback: keep the previous image tag and a pre-migration backup; prefer forward-fix migrations.

## Alternatives considered

1. **Deploy everything to the existing VPS** — rejected by the plan's own constraint; likely
   OOM/CPU starvation alongside n8n and PostgreSQL.
2. **Kubernetes** — explicitly out of scope.
3. **Serverless** — conflicts with long-running workers, object storage and Compose target.

## Consequences

- A host upgrade or new staging VPS is a prerequisite for Phase 6, with cost implications.
- Local developers use Compose or native processes; parity is maintained via the same images.
- Deployment is blocked until human approval; no DNS/firewall changes are made by the agent.

## Open questions

- Staging host provider/size and monthly budget approval.
- Managed PostgreSQL vs containerised PostgreSQL on staging.
- Final hostnames for web/API and cookie domain.
- Whether n8n stays on the existing VPS or moves to its own sandbox instance.
