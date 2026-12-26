"""Agent 4: Optional Gemini Quality Checker.

Evaluates a tailored resume draft for grammar, spelling, factual accuracy against
the original resume, clarity, tone, unsupported claims, repetition, keyword stuffing,
and formatting consistency.

Always optional: users can skip Agent 4 without blocking human approval.
"""

from __future__ import annotations

import json
import uuid
from typing import Optional

from models.schemas import (
    JobDescriptionAnalysis,
    QCReport,
    TailoredResume,
)
from services.gemini_service import GeminiService, get_gemini_service
from services.logger import get_logger

logger = get_logger(__name__)

SYSTEM_INSTRUCTION = """You are Agent 4 — a rigorous Resume Quality Checker and Fact-Verification Auditor.
Compare the tailored resume draft against the original ground-truth resume and the target JD.

Evaluate ALL of these dimensions:
1. grammar — grammatical errors, awkward syntax, tense mismatches (past for old roles, present for current).
2. spelling — typos, misspelled tools/technologies/names.
3. accuracy — any mismatch in dates, titles, employers, education, or numbers vs the original resume.
4. clarity — vague, overly long, or passive bullet points.
5. tone — unprofessional, hyped, or inconsistent tone.
6. unsupported_claim — skills, certifications, metrics, or experiences added that are NOT in the original resume.
7. repetition — repeated verbs, duplicate phrases, or redundant bullets.
8. keyword_stuffing — unnatural clustering or excessive repetition of JD keywords.
9. formatting — inconsistent punctuation, casing, date formats, or section organization.

Score `qc_score` honestly from 0 to 100. Every issue must include a concrete, actionable `suggested_fix`.
Set every issue's `decision` to "pending".
"""


class QualityCheckerAgent:
    """Optional Gemini-powered resume quality auditor."""

    agent_id = "agent_4_quality_checker"
    display_name = "Agent 4 — Quality Checker (Optional)"

    def __init__(self, gemini_service: Optional[GeminiService] = None) -> None:
        self.gemini = gemini_service or get_gemini_service()

    def run(
        self,
        *,
        tailored_resume: TailoredResume,
        raw_resume_text: str,
        jd_analysis: Optional[JobDescriptionAnalysis] = None,
    ) -> QCReport:
        jd_json = json.dumps(jd_analysis.model_dump(), indent=2) if jd_analysis else "{}"
        prompt = (
            "Audit the TAILORED RESUME DRAFT against the ORIGINAL RESUME (ground truth) "
            "and target JOB DESCRIPTION. Return a structured QCReport JSON.\n\n"
            "=== TAILORED RESUME DRAFT (JSON) ===\n"
            f"{json.dumps(tailored_resume.model_dump(), indent=2)}\n\n"
            "=== ORIGINAL RESUME (GROUND TRUTH) ===\n"
            f"{raw_resume_text.strip()}\n\n"
            "=== JOB DESCRIPTION ANALYSIS (JSON) ===\n"
            f"{jd_json}\n"
        )
        logger.info("Running %s.", self.display_name)
        report = self.gemini.generate_structured(
            prompt=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            response_model=QCReport,
            temperature=0.1,
            agent_name=self.display_name,
        )

        # Ensure every issue has a unique ID and starts in pending state
        seen_ids: set[str] = set()
        for idx, issue in enumerate(report.issues, start=1):
            if not issue.id or issue.id in seen_ids:
                issue.id = f"qc_{idx}_{uuid.uuid4().hex[:6]}"
            seen_ids.add(issue.id)
            issue.decision = "pending"

        logger.info(
            "Completed %s (score=%d, issues=%d).",
            self.display_name,
            report.qc_score,
            len(report.issues),
        )
        return report
