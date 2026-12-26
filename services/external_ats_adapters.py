"""Optional external ATS API adapters (Affinda and RChilli).

All external integrations are strictly optional and disabled unless their
environment variables are configured. Errors never crash the core workflow.
"""

from __future__ import annotations

import base64
from typing import List, Optional

import httpx

from config import AppSettings
from models.schemas import ExternalATSResult
from services.logger import get_logger, redact_secrets

logger = get_logger(__name__)


class AffindaATSAdapter:
    """Optional Affinda v3 Resume Parser API adapter."""

    provider = "Affinda"

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    def evaluate(
        self,
        document_bytes: Optional[bytes],
        filename: str = "approved_resume.pdf",
    ) -> ExternalATSResult:
        if not self.settings.is_affinda_configured:
            return ExternalATSResult(
                provider=self.provider,
                configured=False,
                executed=False,
                summary="Not configured. Set AFFINDA_API_KEY and AFFINDA_WORKSPACE_ID in .env to enable.",
            )
        if not document_bytes:
            return ExternalATSResult(
                provider=self.provider,
                configured=True,
                executed=False,
                summary="Skipped: no generated resume document bytes supplied.",
            )

        url = f"{self.settings.affinda_base_url.rstrip('/')}/documents"
        headers = {"Authorization": f"Bearer {self.settings.affinda_api_key}"}
        data = {"workspace": self.settings.affinda_workspace_id}
        files = {"file": (filename, document_bytes, "application/pdf")}

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(url, headers=headers, data=data, files=files)
            if response.status_code >= 400:
                return ExternalATSResult(
                    provider=self.provider,
                    configured=True,
                    executed=True,
                    success=False,
                    error=f"Affinda API returned HTTP {response.status_code}.",
                    summary="External parser call failed; custom ATS results remain valid.",
                )
            payload = response.json()
            parsed_data = payload.get("data", {}) if isinstance(payload, dict) else {}
            skills = parsed_data.get("skills", []) if isinstance(parsed_data, dict) else []
            confidence = None
            if isinstance(payload, dict) and isinstance(payload.get("meta"), dict):
                raw_conf = payload["meta"].get("confidence")
                if isinstance(raw_conf, (int, float)):
                    confidence = round(float(raw_conf) * (100.0 if raw_conf <= 1.0 else 1.0), 1)
            return ExternalATSResult(
                provider=self.provider,
                configured=True,
                executed=True,
                success=True,
                estimated_score=confidence,
                parsed_skills_count=len(skills) if isinstance(skills, list) else None,
                summary="External Affinda document parsing completed.",
                raw_highlights={
                    "Detected skills": str(len(skills)) if isinstance(skills, list) else "N/A",
                    "Parse confidence": f"{confidence:.1f}%" if confidence is not None else "N/A",
                },
            )
        except Exception as exc:
            safe_err = redact_secrets(str(exc))
            logger.warning("Affinda adapter failed: %s", safe_err)
            return ExternalATSResult(
                provider=self.provider,
                configured=True,
                executed=True,
                success=False,
                error=f"Affinda request error: {safe_err}",
                summary="External ATS adapter unavailable.",
            )


class RChilliATSAdapter:
    """Optional RChilli Resume Parser API adapter."""

    provider = "RChilli"

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    def evaluate(
        self,
        document_bytes: Optional[bytes],
        filename: str = "approved_resume.pdf",
    ) -> ExternalATSResult:
        if not self.settings.is_rchilli_configured:
            return ExternalATSResult(
                provider=self.provider,
                configured=False,
                executed=False,
                summary="Not configured. Set RCHILLI_USER_KEY and RCHILLI_SUB_USER_ID in .env to enable.",
            )
        if not document_bytes:
            return ExternalATSResult(
                provider=self.provider,
                configured=True,
                executed=False,
                summary="Skipped: no generated resume document bytes supplied.",
            )

        encoded = base64.b64encode(document_bytes).decode("ascii")
        body = {
            "filedata": encoded,
            "filename": filename,
            "userkey": self.settings.rchilli_user_key,
            "version": "8.0.0",
            "subuserid": self.settings.rchilli_sub_user_id,
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(self.settings.rchilli_base_url, json=body)
            if response.status_code >= 400:
                return ExternalATSResult(
                    provider=self.provider,
                    configured=True,
                    executed=True,
                    success=False,
                    error=f"RChilli API returned HTTP {response.status_code}.",
                    summary="External parser call failed; custom ATS results remain valid.",
                )
            payload = response.json()
            parsed = payload.get("ResumeParserData", {}) if isinstance(payload, dict) else {}
            skills = parsed.get("SegregatedSkill", []) if isinstance(parsed, dict) else []
            return ExternalATSResult(
                provider=self.provider,
                configured=True,
                executed=True,
                success=True,
                parsed_skills_count=len(skills) if isinstance(skills, list) else None,
                summary="External RChilli resume parsing completed.",
                raw_highlights={
                    "Detected skills": str(len(skills)) if isinstance(skills, list) else "N/A",
                },
            )
        except Exception as exc:
            safe_err = redact_secrets(str(exc))
            logger.warning("RChilli adapter failed: %s", safe_err)
            return ExternalATSResult(
                provider=self.provider,
                configured=True,
                executed=True,
                success=False,
                error=f"RChilli request error: {safe_err}",
                summary="External ATS adapter unavailable.",
            )


def run_external_ats_adapters(
    *,
    settings: AppSettings,
    document_bytes: Optional[bytes],
    filename: str = "approved_resume.pdf",
) -> List[ExternalATSResult]:
    """Run all configured optional external ATS adapters."""
    adapters = [AffindaATSAdapter(settings), RChilliATSAdapter(settings)]
    return [adapter.evaluate(document_bytes=document_bytes, filename=filename) for adapter in adapters]
