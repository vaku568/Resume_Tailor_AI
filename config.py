"""Centralized application configuration loaded strictly from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

# Load local .env if present without overriding explicitly exported env vars
load_dotenv(dotenv_path=ENV_FILE, override=False)

PLACEHOLDER_VALUES = {
    "",
    "your_gemini_api_key_here",
    "YOUR_GEMINI_API_KEY",
    "replace_me",
    "changeme",
}

ALLOWED_UPLOAD_EXTENSIONS = (".pdf", ".docx")
MAX_TEXT_LENGTH = 100_000


def _get_int(name: str, default: int, minimum: int = 1, maximum: int = 600) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


def _get_float(name: str, default: float, minimum: float = 0.0, maximum: float = 2.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


@dataclass(frozen=True)
class AppSettings:
    """Immutable runtime settings; secrets are never formatted in __repr__."""

    gemini_model: str
    gemini_temperature: float
    gemini_connect_timeout_seconds: int
    gemini_timeout_seconds: int
    gemini_max_retries: int
    gemini_retry_base_delay_seconds: float
    gemini_retry_max_delay_seconds: float
    gemini_max_concurrency: int
    analysis_execution_mode: str
    max_upload_size_mb: int
    max_revisions: int
    sqlite_db_path: Path
    log_level: str
    affinda_base_url: str
    affinda_workspace_id: str
    rchilli_base_url: str
    rchilli_sub_user_id: str

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def gemini_api_key(self) -> str:
        """Read GEMINI_API_KEY exclusively from the environment."""
        return os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def has_valid_gemini_key_format(self) -> bool:
        key = self.gemini_api_key
        if not key or key.lower() in PLACEHOLDER_VALUES:
            return False
        # Sanity check without leaking or rigidly coupling to one prefix format
        return len(key) >= 20 and not any(ch.isspace() for ch in key)

    @property
    def affinda_api_key(self) -> str:
        return os.getenv("AFFINDA_API_KEY", "").strip()

    @property
    def rchilli_user_key(self) -> str:
        return os.getenv("RCHILLI_USER_KEY", "").strip()

    @property
    def is_affinda_configured(self) -> bool:
        return bool(self.affinda_api_key and self.affinda_workspace_id)

    @property
    def is_rchilli_configured(self) -> bool:
        return bool(self.rchilli_user_key and self.rchilli_sub_user_id)

    def configured_external_ats(self) -> List[str]:
        providers: List[str] = []
        if self.is_affinda_configured:
            providers.append("Affinda")
        if self.is_rchilli_configured:
            providers.append("RChilli")
        return providers

    def validate_startup(self) -> Tuple[bool, List[str]]:
        """Validate required configuration at startup without exposing secret values."""
        errors: List[str] = []
        key = self.gemini_api_key
        if not key:
            errors.append(
                "GEMINI_API_KEY is not set. Add it to your local .env file "
                "(copied from .env.example) or set it as an environment variable."
            )
        elif key.lower() in PLACEHOLDER_VALUES:
            errors.append(
                "GEMINI_API_KEY is still set to a placeholder value. "
                "Update your local .env file with your real Gemini API key."
            )
        elif not self.has_valid_gemini_key_format:
            errors.append(
                "GEMINI_API_KEY format appears invalid (too short or contains whitespace). "
                "Verify the key in your local .env file."
            )

        if not self.gemini_model:
            errors.append("GEMINI_MODEL is empty. Set it in .env (e.g., gemini-3.5-flash-lite).")

        return len(errors) == 0, errors

    def safe_summary(self) -> dict:
        """Non-sensitive configuration snapshot safe for UI display and diagnostics."""
        is_valid, issues = self.validate_startup()
        return {
            "gemini_configured": is_valid,
            "gemini_model": self.gemini_model,
            "gemini_temperature": self.gemini_temperature,
            "gemini_connect_timeout_seconds": self.gemini_connect_timeout_seconds,
            "gemini_timeout_seconds": self.gemini_timeout_seconds,
            "gemini_max_retries": self.gemini_max_retries,
            "gemini_retry_base_delay_seconds": self.gemini_retry_base_delay_seconds,
            "gemini_retry_max_delay_seconds": self.gemini_retry_max_delay_seconds,
            "gemini_max_concurrency": self.gemini_max_concurrency,
            "analysis_execution_mode": self.analysis_execution_mode,
            "max_upload_size_mb": self.max_upload_size_mb,
            "max_revisions": self.max_revisions,
            "external_ats_providers": self.configured_external_ats(),
            "validation_issues": issues,
        }


def load_settings(reload_env: bool = False) -> AppSettings:
    """Load application settings from environment variables."""
    if reload_env:
        load_dotenv(dotenv_path=ENV_FILE, override=False)

    db_raw = os.getenv("SQLITE_DB_PATH", "data/resume_tailor.db").strip() or "data/resume_tailor.db"
    db_path = Path(db_raw)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    mode_raw = os.getenv("ANALYSIS_EXECUTION_MODE", "parallel").strip().lower()
    execution_mode = mode_raw if mode_raw in ("sequential", "parallel") else "parallel"

    base_delay = _get_float("GEMINI_RETRY_BASE_DELAY_SECONDS", 1.0, 0.1, 30.0)
    max_delay = _get_float("GEMINI_RETRY_MAX_DELAY_SECONDS", 20.0, base_delay, 120.0)

    return AppSettings(
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        gemini_temperature=_get_float("GEMINI_TEMPERATURE", 0.2, 0.0, 1.5),
        gemini_connect_timeout_seconds=_get_int("GEMINI_CONNECT_TIMEOUT_SECONDS", 15, 3, 120),
        gemini_timeout_seconds=_get_int("GEMINI_TIMEOUT_SECONDS", 60, 10, 300),
        gemini_max_retries=_get_int("GEMINI_MAX_RETRIES", 4, 1, 8),
        gemini_retry_base_delay_seconds=base_delay,
        gemini_retry_max_delay_seconds=max_delay,
        gemini_max_concurrency=_get_int("GEMINI_MAX_CONCURRENCY", 2, 1, 8),
        analysis_execution_mode=execution_mode,
        max_upload_size_mb=_get_int("MAX_UPLOAD_SIZE_MB", 5, 1, 20),
        max_revisions=_get_int("MAX_REVISIONS", 5, 1, 20),
        sqlite_db_path=db_path,
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        affinda_base_url=os.getenv("AFFINDA_BASE_URL", "https://api.affinda.com/v3").strip(),
        affinda_workspace_id=os.getenv("AFFINDA_WORKSPACE_ID", "").strip(),
        rchilli_base_url=os.getenv(
            "RCHILLI_BASE_URL",
            "https://rest.rchilli.com/RChilliParser/Rchilli/parseResumeBinary",
        ).strip(),
        rchilli_sub_user_id=os.getenv("RCHILLI_SUB_USER_ID", "").strip(),
    )
