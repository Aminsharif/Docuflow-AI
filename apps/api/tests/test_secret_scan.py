"""High-confidence secret scanner tests."""

from scripts.secret_scan import scan_text


def test_detects_high_confidence_tokens() -> None:
    text = "\n".join(
        [
            "key = " + "AKIA" + "1234567890ABCDEF",
            "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
            "api = " + "sk-" + "abcdefghijklmnopqrstuvwxyz123456",
            "github = " + "ghp_" + "abcdefghijklmnopqrstuvwxyz1234567890",
            "slack = " + "xoxb-" + "1234567890-abcdef",
            "google = " + "AIza" + "abcdefghijklmnopqrstuvwxyz123456789",
            "stripe = " + "sk_" + "live_" + "abcdefghijklmnopqrstuv",
        ]
    )

    rules = {finding.rule for finding in scan_text("sample.txt", text)}

    assert rules == {
        "aws_access_key",
        "private_key",
        "openai_api_key",
        "github_token",
        "slack_token",
        "google_api_key",
        "stripe_secret_key",
    }


def test_flags_database_url_passwords_but_allows_placeholders() -> None:
    real_url = "postgresql+asyncpg://user:" + "real-password" + "@db/app"
    findings = scan_text(
        "config.env",
        "\n".join(
            [
                f"DATABASE_URL={real_url}",
                "TEST_DATABASE_URL=postgresql+asyncpg://user:replace-me@db/test",
                "CI_DATABASE_URL=postgresql+asyncpg://user:ci-only-password@db/ci",
            ]
        ),
    )

    assert len(findings) == 1
    assert findings[0].rule == "database_url_password"
    assert findings[0].line == 1


def test_clean_text_has_no_findings() -> None:
    assert scan_text("readme.md", "No credentials here.\n") == []
