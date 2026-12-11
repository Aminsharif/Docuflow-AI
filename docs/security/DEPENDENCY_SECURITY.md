# Dependency and Secret Scanning

- **Status:** Complete for Release 1 codebase
- **Date:** 2026-12-11
- **Task:** Phase 5.7
- **Scope:** Python environment, npm dependency tree and tracked repository files

## Commands

```bash
cd apps/api
uv run pip-audit

cd ../..
npm audit --audit-level=high

cd apps/api
uv run python -m scripts.secret_scan
```

Or:

```bash
make audit
```

## Results at implementation time

### Python

`pip-audit 2.10.1` audited the active `uv` environment, including development tooling:

```text
No known vulnerabilities found
```

### npm

```text
0 vulnerabilities (info, low, moderate, high, critical)
Audited dependencies: 601 total (30 production, 522 development, etc.)
```

### Secrets

`scripts/secret_scan.py` scans tracked text files with high-confidence rules:

- AWS access key IDs;
- private-key blocks;
- OpenAI API keys;
- GitHub tokens;
- Slack tokens;
- Google API keys;
- Stripe live secret keys;
- PostgreSQL URLs containing a non-placeholder password.

Result:

```text
Secret scan passed: 349 tracked files.
```

No credentials were found.

## Triage

| Finding | Severity | Decision |
|---|---|---|
| None — Python | — | No action |
| None — npm | — | No action |
| Placeholder database passwords in `.env.example`, CI workflow and CI documentation | Informational | Allowlisted as `replace-me`, `ci-only-password` or `…`; not deployable secrets |

There are no accepted high or critical dependency vulnerabilities.

## CI gates

- **Backend job:** fails on `pip-audit` findings and secret-scan findings.
- **Frontend job:** fails on high/critical `npm audit` findings.
- **Lockfiles:** `apps/api/uv.lock` and `package-lock.json` remain committed.
- **Dependabot/Renovation:** not configured yet; updates are manual.

## Secret scanner limitations

- Scans **tracked files only**, not git history or untracked local files.
- Uses high-confidence signatures rather than entropy scoring.
- Skips lockfiles, binary files and files larger than 1 MB.
- Does not detect every possible credential format.
- Allows documented local/CI placeholder passwords.
- Output never prints the matched secret value.

## Dependency scanning limitations

- Advisory results depend on the upstream vulnerability database at scan time.
- No container image scanning, license scanning, SBOM publication or SAST.
- No automated dependency-update bot.
- `pip-audit` audits installed packages, not every possible extra/optional dependency.
- A clean scan does not prove the absence of vulnerabilities.

## Policy

- High or critical vulnerabilities block CI.
- Moderate/low findings are triaged with the same urgency as their reachability and exploitability
  justify.
- Any accepted risk must be recorded here with the package, advisory, reason and expiry/review date.
- Secrets must never be committed; production secrets remain environment-managed.
