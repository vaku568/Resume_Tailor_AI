"""Centralized Google Gemini API client shared by all five AI agents.

Uses the official Google Gen AI Python SDK (`google-genai`).
Reads GEMINI_API_KEY and GEMINI_MODEL exclusively from environment variables.
Never logs, returns, or exposes secret keys, resume text, or candidate PII.
"""

from __future__ import annotations

import json
import random
import re
import ssl
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from config import AppSettings, load_settings
from services.logger import get_logger, redact_secrets

T = TypeVar("T", bound=BaseModel)
logger = get_logger(__name__)

_TRANSIENT_HTTP_CODES = {408, 425, 500, 502, 503, 504}
_PERMANENT_AUTH_CODES = {401, 403}
_NOT_FOUND_CODES = {404}


class GeminiServiceError(Exception):
    """Base error raised by GeminiService with user-friendly messages."""


class GeminiConfigurationError(GeminiServiceError):
    """Raised when GEMINI_API_KEY or GEMINI_MODEL is missing, invalid, or retired."""


class GeminiRateLimitError(GeminiServiceError):
    """Raised when Gemini API rate limits persist after retries."""


class GeminiNetworkError(GeminiServiceError):
    """Raised when network/connection/SSL/disconnect errors persist after retries."""


class GeminiServiceUnavailableError(GeminiNetworkError):
    """Raised when Gemini returns persistent HTTP 503 / high-demand overload errors."""


class GeminiResponseError(GeminiServiceError):
    """Raised when Gemini returns empty or invalid structured JSON."""


def _extract_http_status(exc: Exception) -> Optional[int]:
    """Extract numeric HTTP status code from SDK or httpx exceptions when available."""
    for attr in ("code", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    response = getattr(exc, "response", None)
    if response is not None:
        status = getattr(response, "status_code", None)
        if isinstance(status, int):
            return status
    match = re.search(r"\b(400|401|403|404|408|425|429|500|502|503|504)\b", str(exc))
    return int(match.group(1)) if match else None


def _is_rate_limit_error(exc: Exception) -> bool:
    if _extract_http_status(exc) == 429:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "429",
            "rate limit",
            "resource_exhausted",
            "quota exceeded",
            "too many requests",
        )
    )


def _is_permanent_config_error(exc: Exception) -> bool:
    status = _extract_http_status(exc)
    if status in _PERMANENT_AUTH_CODES or status in _NOT_FOUND_CODES:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "api_key_invalid",
            "invalid api key",
            "permission_denied",
            "no longer available",
            "not_found",
        )
    )


def _is_transient_error(exc: Exception) -> bool:
    """Detect temporary server, network, disconnect, SSL, EOF, and timeout errors."""
    if _is_permanent_config_error(exc):
        return False

    status = _extract_http_status(exc)
    if status in _TRANSIENT_HTTP_CODES:
        return True

    if isinstance(
        exc,
        (
            httpx.TransportError,
            httpx.TimeoutException,
            httpx.RemoteProtocolError,
            TimeoutError,
            ConnectionError,
            ssl.SSLError,
        ),
    ):
        return True

    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "503",
            "504",
            "500",
            "502",
            "408",
            "unavailable",
            "deadline exceeded",
            "timeout",
            "timed out",
            "temporarily",
            "server disconnected",
            "disconnected without sending",
            "remoteprotocolerror",
            "remote protocol",
            "connection reset",
            "connection aborted",
            "connection refused",
            "connection error",
            "unexpected_eof",
            "eof occurred",
            "ssl:",
            "broken pipe",
            "readerror",
            "connecterror",
            "readtimeout",
            "connecttimeout",
            "incomplete read",
            "overloaded",
            "capacity",
        )
    )


def is_connection_or_capacity_error(exc_or_message: Exception | str) -> bool:
    """Used by workflow orchestration to decide whether to fall back to sequential execution."""
    if isinstance(exc_or_message, (GeminiNetworkError, GeminiRateLimitError)):
        return True
    if isinstance(exc_or_message, GeminiConfigurationError):
        return False
    if isinstance(exc_or_message, Exception):
        return _is_transient_error(exc_or_message) or _is_rate_limit_error(exc_or_message)
    msg = str(exc_or_message).lower()
    return any(
        token in msg
        for token in (
            "server disconnected",
            "disconnected without sending",
            "connection",
            "ssl",
            "eof",
            "timeout",
            "timed out",
            "rate limit",
            "429",
            "503",
            "504",
            "502",
            "500",
            "unavailable",
            "capacity",
            "overloaded",
            "network",
        )
    )


def _strip_markdown_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _extract_json_object(raw_text: str) -> str:
    cleaned = _strip_markdown_fences(raw_text)
    if cleaned.startswith("{") or cleaned.startswith("["):
        return cleaned
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _extract_retry_after_seconds(exc: Exception, max_cap: float = 60.0) -> Optional[float]:
    """Parse HTTP Retry-After header (seconds or HTTP-date) when provided by the server."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else getattr(exc, "headers", None)
    if not headers or not hasattr(headers, "items"):
        return None

    raw_val: Optional[str] = None
    for key, val in headers.items():
        if str(key).lower() == "retry-after" and val is not None:
            raw_val = str(val).strip()
            break
    if not raw_val:
        return None

    try:
        seconds = float(raw_val)
        return max(0.0, min(max_cap, seconds))
    except ValueError:
        pass

    try:
        target_dt = parsedate_to_datetime(raw_val)
        if target_dt.tzinfo is None:
            target_dt = target_dt.replace(tzinfo=timezone.utc)
        delta = (target_dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(max_cap, delta))
    except Exception:
        return None


def _is_service_unavailable_error(exc: Exception) -> bool:
    """Detect temporary HTTP 503 / high-demand overload spikes distinctly from permanent errors."""
    if _is_permanent_config_error(exc):
        return False
    if _extract_http_status(exc) == 503:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "503",
            "unavailable",
            "high demand",
            "spikes in demand",
            "overloaded",
            "capacity",
        )
    )


def _compute_backoff_delay(
    attempt: int,
    *,
    base_delay: float = 1.0,
    max_delay: float = 20.0,
    is_rate_limit: bool = False,
    is_unavailable: bool = False,
    retry_after: Optional[float] = None,
) -> float:
    """Exponential backoff with randomized jitter, respecting Retry-After when present."""
    jitter = random.uniform(0.25, 1.0)
    if retry_after is not None:
        return max(0.1, min(max_delay * 2.0, retry_after + random.uniform(0.1, 0.5)))
    effective_base = base_delay * (2.0 if (is_rate_limit or is_unavailable) else 1.0)
    return min(max_delay, effective_base * (2 ** (attempt - 1)) + jitter)


class GeminiService:
    """Thread-safe lazy Gemini client wrapper with hardened timeouts, retries, and safe logging."""

    def __init__(self, settings: Optional[AppSettings] = None) -> None:
        self.settings = settings or load_settings()
        self._client: Any = None
        self._client_lock = threading.Lock()
        max_conc = max(1, int(getattr(self.settings, "gemini_max_concurrency", 2)))
        self._concurrency_semaphore = threading.BoundedSemaphore(max_conc)

    @property
    def model_name(self) -> str:
        return self.settings.gemini_model

    def validate_configuration(self) -> None:
        """Raise GeminiConfigurationError if API key or model configuration is invalid."""
        is_valid, issues = self.settings.validate_startup()
        if not is_valid:
            raise GeminiConfigurationError(" ".join(issues))

    def _build_client(self) -> Any:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise GeminiConfigurationError(
                "The official 'google-genai' SDK is not installed. "
                "Run: pip install -r requirements.txt"
            ) from exc

        connect_t = float(getattr(self.settings, "gemini_connect_timeout_seconds", 15))
        read_t = float(self.settings.gemini_timeout_seconds)

        # Short keep-alive expiry prevents reusing half-closed NAT/hotspot TCP sockets
        timeout = httpx.Timeout(connect=connect_t, read=read_t, write=read_t, pool=connect_t)
        limits = httpx.Limits(max_connections=8, max_keepalive_connections=2, keepalive_expiry=5.0)
        http_client = httpx.Client(timeout=timeout, limits=limits, http2=False)

        http_options = types.HttpOptions(
            timeout=int(read_t * 1000),
            httpx_client=http_client,
        )
        client = genai.Client(
            api_key=self.settings.gemini_api_key,
            http_options=http_options,
        )
        logger.info(
            "Initialized Gemini client | model=%s | connect_timeout=%.0fs | read_timeout=%.0fs | keepalive_expiry=5s",
            self.model_name,
            connect_t,
            read_t,
        )
        return client

    def _get_client(self) -> Any:
        self.validate_configuration()
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self._client = self._build_client()
        return self._client

    def _reset_client(self, reason: str) -> None:
        """Discard a stale HTTP connection pool after disconnect/SSL/EOF errors."""
        with self._client_lock:
            old = self._client
            self._client = None
        if old is not None:
            try:
                close_fn = getattr(old, "close", None)
                if callable(close_fn):
                    close_fn()
            except Exception:
                pass
            logger.warning("Reset Gemini HTTP client pool after %s.", reason)

    def _invoke_with_retry(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_schema: Optional[Type[BaseModel]] = None,
        temperature: Optional[float] = None,
        agent_name: str = "GeminiService",
    ) -> str:
        from google.genai import types

        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": self.settings.gemini_temperature if temperature is None else temperature,
        }
        if response_schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_schema"] = response_schema

        gen_config = types.GenerateContentConfig(**config_kwargs)
        max_attempts = max(1, self.settings.gemini_max_retries)
        last_error: Optional[Exception] = None
        overall_t0 = time.monotonic()

        for attempt in range(1, max_attempts + 1):
            attempt_t0 = time.monotonic()
            try:
                client = self._get_client()
                logger.info(
                    "Gemini request started | agent=%s | model=%s | attempt=%d/%d | structured=%s | max_concurrency=%d",
                    agent_name,
                    self.model_name,
                    attempt,
                    max_attempts,
                    response_schema is not None,
                    int(getattr(self.settings, "gemini_max_concurrency", 2)),
                )
                with self._concurrency_semaphore:
                    response = client.models.generate_content(
                        model=self.model_name,
                        contents=prompt,
                        config=gen_config,
                    )
                text = getattr(response, "text", None)
                if not text or not str(text).strip():
                    raise GeminiResponseError(
                        "Gemini returned an empty response. Please retry this step."
                    )
                duration = time.monotonic() - attempt_t0
                logger.info(
                    "Gemini request completed | agent=%s | model=%s | attempt=%d/%d | duration=%.2fs | status=succeeded",
                    agent_name,
                    self.model_name,
                    attempt,
                    max_attempts,
                    duration,
                )
                return str(text).strip()

            except GeminiServiceError:
                raise
            except Exception as exc:
                duration = time.monotonic() - attempt_t0
                total_duration = time.monotonic() - overall_t0
                exc_type = type(exc).__name__
                http_status = _extract_http_status(exc)
                safe_msg = redact_secrets(str(exc))
                last_error = exc

                is_perm = _is_permanent_config_error(exc)
                is_rate = _is_rate_limit_error(exc)
                is_503 = _is_service_unavailable_error(exc)
                is_temp = _is_transient_error(exc) or is_503
                base_delay = float(getattr(self.settings, "gemini_retry_base_delay_seconds", 1.0))
                max_delay = float(getattr(self.settings, "gemini_retry_max_delay_seconds", 20.0))
                retry_after = _extract_retry_after_seconds(exc, max_cap=max_delay * 2.0)

                if not is_perm and attempt < max_attempts and (is_rate or is_temp):
                    if not is_rate and not is_503:
                        # Force fresh TCP/TLS socket pool on disconnect / SSL / timeout errors
                        self._reset_client(f"{exc_type} on {agent_name}")
                    delay = _compute_backoff_delay(
                        attempt,
                        base_delay=base_delay,
                        max_delay=max_delay,
                        is_rate_limit=is_rate,
                        is_unavailable=is_503,
                        retry_after=retry_after,
                    )
                    logger.warning(
                        "Gemini transient failure | agent=%s | model=%s | attempt=%d/%d | "
                        "duration=%.2fs | exception_type=%s | http_status=%s | retry_after=%s | retry_in=%.2fs | status=retrying",
                        agent_name,
                        self.model_name,
                        attempt,
                        max_attempts,
                        duration,
                        exc_type,
                        http_status if http_status is not None else "none",
                        f"{retry_after:.2f}s" if retry_after is not None else "none",
                        delay,
                    )
                    time.sleep(delay)
                    continue

                logger.error(
                    "Gemini request failed | agent=%s | model=%s | attempt=%d/%d | "
                    "total_duration=%.2fs | exception_type=%s | http_status=%s | status=failed",
                    agent_name,
                    self.model_name,
                    attempt,
                    max_attempts,
                    total_duration,
                    exc_type,
                    http_status if http_status is not None else "none",
                )

                if is_rate:
                    raise GeminiRateLimitError(
                        f"Gemini API rate limit / quota reached for {agent_name} after {attempt} attempt(s). "
                        "Wait a moment and retry, or check your Gemini API quota."
                    ) from None
                if http_status in _PERMANENT_AUTH_CODES or "api_key_invalid" in safe_msg.lower() or "invalid api key" in safe_msg.lower():
                    raise GeminiConfigurationError(
                        "Gemini API authentication failed. Check that GEMINI_API_KEY in your local "
                        ".env file is valid and authorized for the configured model."
                    ) from None
                if http_status in _NOT_FOUND_CODES or "not_found" in safe_msg.lower() or "no longer available" in safe_msg.lower():
                    raise GeminiConfigurationError(
                        f"Configured Gemini model '{self.model_name}' is not available for this API key. "
                        "Update GEMINI_MODEL in your local .env file (e.g., gemini-3.5-flash-lite). "
                        f"Details: {safe_msg}"
                    ) from None
                if is_503:
                    raise GeminiServiceUnavailableError(
                        f"Gemini model '{self.model_name}' is temporarily experiencing high demand (HTTP 503) "
                        f"for {agent_name} after {attempt} attempt(s). "
                        "Any completed agent results were preserved. Wait a moment and click Retry Failed Agent(s) Only, "
                        "or switch to Sequential mode."
                    ) from None
                if is_temp:
                    raise GeminiNetworkError(
                        f"Network/connection error while contacting Gemini for {agent_name} "
                        f"after {attempt} attempt(s) ({exc_type}: {safe_msg}). "
                        "Retry this agent or switch to Sequential execution mode."
                    ) from None
                raise GeminiServiceError(
                    f"Gemini API call failed for {agent_name} ({exc_type}): {safe_msg}"
                ) from None

        raise GeminiServiceError(
            f"Gemini API call failed for {agent_name} after {max_attempts} attempts: {redact_secrets(str(last_error))}"
        )

    def generate_text(
        self,
        *,
        prompt: str,
        system_instruction: str,
        temperature: Optional[float] = None,
        agent_name: str = "GeminiService",
    ) -> str:
        """Generate plain text response from Gemini."""
        return self._invoke_with_retry(
            prompt=prompt,
            system_instruction=system_instruction,
            response_schema=None,
            temperature=temperature,
            agent_name=agent_name,
        )

    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_model: Type[T],
        temperature: Optional[float] = None,
        agent_name: str = "GeminiService",
    ) -> T:
        """Generate and validate a structured JSON output matching a Pydantic model."""
        raw_text = self._invoke_with_retry(
            prompt=prompt,
            system_instruction=system_instruction,
            response_schema=response_model,
            temperature=temperature,
            agent_name=agent_name,
        )
        json_text = _extract_json_object(raw_text)
        try:
            payload = json.loads(json_text)
            return response_model.model_validate(payload)
        except (json.JSONDecodeError, ValidationError) as first_err:
            logger.warning(
                "Structured output validation failed | agent=%s | model=%s | schema=%s | status=repairing",
                agent_name,
                self.model_name,
                response_model.__name__,
            )
            repair_prompt = (
                "The previous response did not match the required JSON schema.\n"
                f"Validation error: {redact_secrets(str(first_err))[:500]}\n"
                f"Previous output:\n{raw_text[:8000]}\n\n"
                "Return ONLY valid JSON conforming strictly to the schema. "
                "Do not fabricate facts; preserve all original information."
            )
            repaired_text = self._invoke_with_retry(
                prompt=repair_prompt,
                system_instruction=system_instruction,
                response_schema=response_model,
                temperature=0.0,
                agent_name=f"{agent_name} (JSON repair)",
            )
            try:
                repaired_payload = json.loads(_extract_json_object(repaired_text))
                return response_model.model_validate(repaired_payload)
            except (json.JSONDecodeError, ValidationError) as second_err:
                raise GeminiResponseError(
                    f"Gemini returned invalid structured data for {response_model.__name__}: "
                    f"{redact_secrets(str(second_err))}"
                ) from None

    def health_check(self) -> dict[str, Any]:
        """Lightweight live connectivity check without exposing secrets."""
        self.validate_configuration()
        t0 = time.monotonic()
        reply = self.generate_text(
            prompt="Reply with exactly the word: OK",
            system_instruction="You are a connectivity check helper.",
            temperature=0.0,
            agent_name="HealthCheck",
        )
        return {
            "ok": "ok" in reply.lower(),
            "model": self.model_name,
            "duration_seconds": round(time.monotonic() - t0, 2),
            "reply_preview": reply[:20],
        }


_shared_service: Optional[GeminiService] = None


def get_gemini_service(settings: Optional[AppSettings] = None, force_new: bool = False) -> GeminiService:
    """Return the centralized shared GeminiService instance used by all five agents."""
    global _shared_service
    if force_new or _shared_service is None or settings is not None:
        service = GeminiService(settings=settings)
        if settings is None:
            _shared_service = service
        return service
    return _shared_service
