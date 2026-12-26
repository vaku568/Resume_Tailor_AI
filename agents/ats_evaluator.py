"""Agent 5: Advanced ATS Evaluator.

Runs ONLY after human approval and version freeze.
Combines:
1. Custom Python deterministic ATS engine (always runs, free & transparent)
2. Optional external ATS API adapters (Affinda / RChilli, only when configured)
3. Optional Gemini-based qualitative assessment (distinctly labeled)
"""

from __future__ import annotations

import json
from typing import List, Optional

from config import AppSettings, load_settings
from models.schemas import (
    ApprovalRecord,
    FinalATSReport,
    GeminiATSAssessment,
    JobDescriptionAnalysis,
    TailoredResume,
)
from services.ats_engine import CustomATSEngine
from services.external_ats_adapters import run_external_ats_adapters
from services.gemini_service import GeminiService, GeminiServiceError, get_gemini_service
from services.logger import get_logger

logger = get_logger(__name__)

GEMINI_ATS_SYSTEM_INSTRUCTION = """You are Agent 5's optional qualitative ATS Evaluator.
Review the APPROVED, FROZEN resume against the analyzed job description and the custom
Python ATS breakdown. Provide an honest qualitative evaluation JSON matching `GeminiATSAssessment`.

Clearly acknowledge that this is an AI-assisted qualitative assessment — NOT an actual
proprietary employer ATS score.
"""


class ApprovalRequiredError(Exception):
    """Raised if Agent 5 is invoked before human approval freezes the resume."""


class ATSEvaluatorAgent:
    """Evaluates ONLY approved, frozen resumes using custom ATS + optional external & Gemini checks."""

    agent_id = "agent_5_ats_evaluator"
    display_name = "Agent 5 — Advanced ATS Evaluator"

    def __init__(
        self,
        settings: Optional[AppSettings] = None,
        gemini_service: Optional[GeminiService] = None,
        custom_engine: Optional[CustomATSEngine] = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.gemini = gemini_service or get_gemini_service(self.settings)
        self.custom_engine = custom_engine or CustomATSEngine()

    def run(
        self,
        *,
        approved_resume: TailoredResume,
        approval_record: Optional[ApprovalRecord],
        jd_analysis: JobDescriptionAnalysis,
        raw_jd_text: str = "",
        include_gemini_assessment: bool = False,
        include_external_ats: bool = True,
        document_bytes: Optional[bytes] = None,
        document_filename: str = "approved_resume.pdf",
    ) -> FinalATSReport:
        if (
            approval_record is None
            or not approval_record.is_frozen
            or not approval_record.approved_version_id
        ):
            raise ApprovalRequiredError(
                "ATS evaluation is strictly blocked until the resume is approved and frozen by a human reviewer."
            )

        logger.info(
            "Running %s on approved version %s.",
            self.display_name,
            approval_record.approved_version_id,
        )

        # 1. Always run deterministic custom Python ATS engine
        custom_score = self.custom_engine.evaluate(
            resume=approved_resume,
            jd_analysis=jd_analysis,
            raw_jd_text=raw_jd_text,
        )
        sources: List[str] = ["Custom Python ATS Engine (Estimated)"]

        # 2. Optional external ATS adapters (never mandatory)
        external_results = []
        if include_external_ats:
            external_results = run_external_ats_adapters(
                settings=self.settings,
                document_bytes=document_bytes,
                filename=document_filename,
            )
            for res in external_results:
                if res.executed and res.success:
                    sources.append(f"External ATS API: {res.provider}")

        # 3. Optional Gemini qualitative assessment
        gemini_assessment: Optional[GeminiATSAssessment] = None
        gemini_error: Optional[str] = None
        if include_gemini_assessment:
            try:
                prompt = (
                    "Provide a qualitative ATS compatibility assessment comparing the approved resume "
                    "against the job description and custom ATS metrics.\n\n"
                    "=== APPROVED RESUME (JSON) ===\n"
                    f"{json.dumps(approved_resume.model_dump(), indent=2)}\n\n"
                    "=== JOB DESCRIPTION ANALYSIS (JSON) ===\n"
                    f"{json.dumps(jd_analysis.model_dump(), indent=2)}\n\n"
                    "=== CUSTOM PYTHON ATS SUMMARY (JSON) ===\n"
                    f"{json.dumps(custom_score.model_dump(), indent=2)}\n"
                )
                gemini_assessment = self.gemini.generate_structured(
                    prompt=prompt,
                    system_instruction=GEMINI_ATS_SYSTEM_INSTRUCTION,
                    response_model=GeminiATSAssessment,
                    temperature=0.1,
                    agent_name=self.display_name,
                )
                sources.append(f"Gemini Qualitative Assessment ({self.gemini.model_name})")
            except GeminiServiceError as exc:
                gemini_error = str(exc)
                logger.warning("Optional Gemini ATS assessment failed: %s", gemini_error)
            except Exception as exc:
                gemini_error = f"Optional Gemini ATS assessment unavailable: {exc}"
                logger.warning("Optional Gemini ATS assessment error: %s", gemini_error)

        report = FinalATSReport(
            approved_version_id=approval_record.approved_version_id,
            custom_ats=custom_score,
            external_ats_results=external_results,
            gemini_assessment=gemini_assessment,
            gemini_assessment_error=gemini_error,
            evaluation_sources=sources,
        )
        logger.info(
            "Completed %s (custom_overall=%.1f, sources=%s).",
            self.display_name,
            custom_score.overall_score,
            sources,
        )
        return report
