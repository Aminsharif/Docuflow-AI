"""High-confidence secret scanner for tracked repository files.

The scanner intentionally focuses on token formats and credentialed database URLs
rather than broad entropy heuristics. It never prints the matched secret value.
"""

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

_SKIP_PATHS = {
    "apps/api/uv.lock",
    "package-lock.json",
}
_ALLOWED_PASSWORDS = {
    "ci-only-password",
    "replace-me",
    "…",
    "***",
}

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "private_key",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    ),
    ("openai_api_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe_secret_key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b")),
    (
        "database_url_password",
        re.compile(
            r"\bpostgres(?:ql)?(?:\+asyncpg)?://[^:\s/]+:([^@\s]+)@",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str


def scan_text(path: str, text: str) -> list[Finding]:
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in _PATTERNS:
            for match in pattern.finditer(line):
                if rule == "database_url_password":
                    password = match.group(1)
                    if password in _ALLOWED_PASSWORDS or password.startswith("${"):
                        continue
                findings.append(Finding(path=path, line=line_number, rule=rule))
    return findings


def tracked_files(root: Path) -> list[str]:
    output = subprocess.check_output(
        ["git", "ls-files", "-z"],
        cwd=root,
    )
    return [
        item.decode("utf-8", errors="replace")
        for item in output.split(b"\x00")
        if item and item.decode("utf-8", errors="replace") not in _SKIP_PATHS
    ]


def scan_repository(root: Path = REPO_ROOT) -> list[Finding]:
    findings: list[Finding] = []
    for relative in tracked_files(root):
        path = root / relative
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data or len(data) > 1_000_000:
            continue
        findings.extend(scan_text(relative, data.decode("utf-8", errors="ignore")))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()
    findings = scan_repository(args.root)
    if findings:
        for finding in findings:
            sys.stderr.write(f"{finding.path}:{finding.line}: {finding.rule}\n")
        sys.stderr.write(f"Secret scan failed: {len(findings)} finding(s).\n")
        return 1
    count = len(tracked_files(args.root))
    sys.stdout.write(f"Secret scan passed: {count} tracked files.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
