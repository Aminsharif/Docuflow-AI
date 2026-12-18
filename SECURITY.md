# Security Policy

DocuFlow AI is pre-1.0 and has no production deployment. We still welcome private reports for
security issues in the source, local stack, demo boundary, upload processing, authentication and
webhook handling.

## Reporting a vulnerability

**Do not open a public issue containing exploit details, credentials or customer data.**

Preferred channel: [GitHub private vulnerability reporting](https://github.com/Aminsharif/Docuflow-AI/security/advisories/new).
If that form is unavailable, contact the repository owner privately through
[GitHub](https://github.com/Aminsharif) and share only enough detail to establish a private
channel.

Please include:

- the affected revision or component;
- a minimal reproduction with synthetic data;
- expected and actual behavior;
- the security impact you believe it has.

Never send real invoice contents, API keys, passwords, session cookies or personal data. Redact
secrets from logs and screenshots.

## Scope

In scope:

- the API, web app, worker, scripts, migrations and n8n workflow definitions in this repository;
- authorization and tenant-isolation boundaries;
- authentication, session and CSRF handling;
- upload parsing, object storage and download authorization;
- webhook signing, callback verification and integration-secret handling.

Not in scope:

- a hosted production service (none currently exists);
- testing against systems or data you do not own;
- social engineering or denial-of-service against third-party services.

The known residual risks and deployment blockers are documented in
[`docs/security/SECURITY.md`](docs/security/SECURITY.md). A report is still useful if it adds a
concrete exploit path, new impact or a reproducible fix for one of those risks.

## Supported versions

Only the latest commit on the `main` branch is supported. There are no released versions, no
production deployment and no response-time SLA. The project is maintained on a best-effort basis.
