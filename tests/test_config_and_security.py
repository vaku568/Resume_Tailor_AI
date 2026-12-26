"""Tests for startup validation, secret redaction, and .gitignore hygiene."""

from __future__ import annotations

from pathlib import Path

from config import load_settings
from services.logger import redact_secrets


def test_missing_api_key_detected(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    settings = load_settings(reload_env=False)
    is_valid, issues = settings.validate_startup()
    assert is_valid is False
    assert any("GEMINI_API_KEY" in msg for msg in issues)


def test_placeholder_api_key_rejected(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    settings = load_settings(reload_env=False)
    is_valid, issues = settings.validate_startup()
    assert is_valid is False
    assert any("placeholder" in msg.lower() for msg in issues)


def test_safe_summary_never_contains_secret(monkeypatch):
    fake_secret = "AIzaSyTestSecretValue1234567890ABCDEF"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)
    settings = load_settings(reload_env=False)
    summary = settings.safe_summary()
    assert fake_secret not in str(summary)
    assert summary["gemini_configured"] is True


def test_redact_secrets_strips_keys(monkeypatch):
    fake_secret = "super_secret_token_987654321"
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)
    cleaned = redact_secrets(f"Request failed with api_key={fake_secret} and Bearer abcdefghijklmnop")
    assert fake_secret not in cleaned
    assert "[REDACTED]" in cleaned


def test_gitignore_excludes_env():
    gitignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore
    assert "!.env.example" in gitignore


def test_transient_ssl_eof_detected_for_retry():
    from services.gemini_service import _is_transient_error

    assert _is_transient_error(RuntimeError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol"))
    assert _is_transient_error(RuntimeError("503 Service Unavailable"))
    assert not _is_transient_error(RuntimeError("404 NOT_FOUND model retired"))
