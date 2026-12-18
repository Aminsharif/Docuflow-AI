# Privacy Notice

- **Status:** Draft product notice for the showcase; not legal advice
- **Date:** 2026-12-11
- **Task:** Phase 5.8
- **Related:** `docs/security/RETENTION.md`, `docs/security/SECURITY.md`

DocuFlow AI processes supplier invoices for the organization that creates the workspace. This notice
explains what the application collects and which external processors it can use. It does not claim
GDPR, SOC 2 or any other certification.

## Data we process

| Category | Examples | Purpose |
|---|---|---|
| Account data | Name, email, password hash, session records | Authentication and workspace access |
| Organization data | Organization name, slug, members, roles, settings | Tenant isolation and permissions |
| Document data | Uploaded invoice PDFs/images, filenames, checksums, page counts | Extraction and source review |
| Extracted business data | Vendor, invoice number, dates, currency, totals, line items | Review, validation and approval |
| Review records | Field changes, approvals/rejections, comments, audit events | Accountability and workflow history |
| Operational data | Request IDs, job attempts, workflow execution status, sanitized errors | Reliability and security |
| Demo data | Fictional invoices only | Safe public product tour |

We do not sell personal data. We do not use invoice contents for advertising.

## Why we process it

- provide authentication and organization access;
- extract structured invoice fields;
- validate totals, dates, required fields and duplicates;
- allow authorized humans to review, approve or reject;
- deliver approved events to the configured n8n workflow;
- maintain audit, security and reliability records.

AI never approves invoices and never triggers external actions.

## External processors

Depending on configuration, data may be sent to:

| Processor | Data | Purpose |
|---|---|---|
| OpenAI | Extracted document text or rendered page images | OCR/structured invoice extraction |
| Cloudflare R2 (or another configured S3-compatible store) | Original files | Private object storage in production |
| n8n | Approved/rejected invoice summary events | Customer-configured automation |
| Hosting/PostgreSQL provider | Application records and logs | Application operation |
| Email provider (`console` in development or configured SMTP) | Account, verification, password-reset and invitation email | Implemented |

No live OpenAI call is made by the automated test suite or the public demo. The demo uses prepared
fictional fixtures.

### International processing

AI/OCR and storage providers may process data outside the user's country. Production deployments
must select providers and regions appropriate to their legal and contractual obligations.

## Retention and deletion

See [`RETENTION.md`](RETENTION.md).

- Documents are kept until an Owner/Admin deletes them, unless age-based retention is enabled.
- Demo sessions expire after 60 minutes and are cleaned up by the worker.
- Deleting a document removes its object, extracted data, validation, approvals, jobs and related
  outbox/workflow rows, and writes an audit entry.
- Audit records are retained for accountability and do not include source files.
- Organization/account self-service deletion is not implemented yet.

## Security

- Organization-scoped authorization on every protected resource.
- Private object storage and authorized downloads.
- Argon2id password hashing, HttpOnly sessions, CSRF protection and rate limits.
- AES-GCM encryption for integration signing secrets.
- HMAC-signed webhooks and authenticated callbacks.
- Structured logs that avoid document contents and secrets.

See `docs/security/SECURITY.md` for the full threat model and residual risks.

## Demo data

The public demo contains three fictional invoices and no real customer data. It cannot upload files,
call AI providers, configure integrations or trigger external actions.

## Your choices

- Owners/Admins can delete documents in the application.
- Owners/Admins can change member roles and remove members. Member suspension and self-service
  account deletion are not implemented.
- For access, correction or full tenant deletion requests, contact the deployment operator.

**Privacy contact:** configure a real monitored address before any public deployment. No
production contact has been invented in this repository.

## Changes

This notice must be reviewed when processors, retention periods or deployment regions change. It
must not be presented as a legal compliance certification.
