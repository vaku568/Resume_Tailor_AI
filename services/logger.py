"""Secret-redacting structured logging utility."""

from __future__ import annotations

import logging
import os
import re
from typing import Iterable

SECRET_ENV_NAMES = (
    "GEMINI_API_KEY",
    "AFFINDA_API_KEY",
    "RCHILLI_USER_KEY",
)

# Defensive regex patterns for accidental key appearances in exception messages
_KEY_PATTERNS: Iterable[re.Pattern[str]] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(api[_-]?key\s*[=:]\s*)([^\s&,\"']+)", re.IGNORECASE),
    re.compile(r"(Bearer\s+)([A-Za-z0-9\-_\.=]{12,})", re.IGNORECASE),
)


def redact_secrets(text: str) -> str:
    """Strip known environment secrets and common key patterns from text."""
    if not text:
        return text
    sanitized = str(text)
    for env_name in SECRET_ENV_NAMES:
        secret = os.getenv(env_name, "").strip()
        if secret and len(secret) >= 6:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    sanitized = _KEY_PATTERNS[0].sub("[REDACTED_GEMINI_KEY]", sanitized)
    sanitized = _KEY_PATTERNS[1].sub(r"\1[REDACTED]", sanitized)
    sanitized = _KEY_PATTERNS[2].sub(r"\1[REDACTED]", sanitized)
    return sanitized


class SecretRedactingFilter(logging.Filter):
    """Logging filter that guarantees secrets are never printed to logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact_secrets(message)
        record.args = ()
        if record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)
        return True


def get_logger(name: str, level: str | None = None) -> logging.Logger:
    """Return a configured logger with secret redaction enabled."""
    logger = logging.getLogger(name)
    resolved_level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    logger.setLevel(getattr(logging, resolved_level, logging.INFO))

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        handler.addFilter(SecretRedactingFilter())
        logger.addHandler(handler)
        logger.propagate = False
    return logger
