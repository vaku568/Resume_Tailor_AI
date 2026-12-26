"""Agent 2: Job Description Analyzer.

Extracts structured role requirements, keywords, and importance classifications
from the target job description.
"""

from __future__ import annotations

from typing import Optional

from models.schemas import JobDescriptionAnalysis
from services.gemini_service import GeminiService, get_gemini_service
from services.logger import get_logger

logger = get_logger(__name__)

SYSTEM_INSTRUCTION = """You are Agent 2 — an expert Job Description Analyzer.
Analyze the provided job description and return structured JSON matching the schema.

STRICT RULES:
1. Extract ONLY requirements, skills, keywords, and details present in the job description.
2. Distinguish clearly between mandatory/required skills and preferred/nice-to-have skills.
3. Extract high-value ATS keywords (exact technical terms, methodologies, tools, domain terms).
4. Classify each key requirement in `classified_requirements` by category and importance:
   - critical: non-negotiable core requirements / deal-breakers
   - high: strongly required skills or responsibilities
   - medium: standard qualifications or helpful competencies
   - low: nice-to-have bonuses
5. Provide a concise `role_focus_summary` describing what the hiring team prioritizes.
"""


class JobDescriptionAnalyzerAgent:
    """Analyzes a target job description into structured JobDescriptionAnalysis JSON."""

    agent_id = "agent_2_job_analyzer"
    display_name = "Agent 2 — Job Description Analyzer"

    def __init__(self, gemini_service: Optional[GeminiService] = None) -> None:
        self.gemini = gemini_service or get_gemini_service()

    def run(self, job_description_text: str) -> JobDescriptionAnalysis:
        if not job_description_text or len(job_description_text.strip()) < 30:
            raise ValueError("Job description text is empty or too short for analysis.")

        prompt = (
            "Analyze the following job description and return the complete structured "
            "JobDescriptionAnalysis JSON with requirements classified by importance.\n\n"
            "--- JOB DESCRIPTION START ---\n"
            f"{job_description_text.strip()}\n"
            "--- JOB DESCRIPTION END ---"
        )
        logger.info("Running %s.", self.display_name)
        analysis = self.gemini.generate_structured(
            prompt=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            response_model=JobDescriptionAnalysis,
            temperature=0.1,
            agent_name=self.display_name,
        )
        logger.info(
            "Completed %s (mandatory=%d, preferred=%d, ats_keywords=%d).",
            self.display_name,
            len(analysis.mandatory_skills),
            len(analysis.preferred_skills),
            len(analysis.ats_keywords),
        )
        return analysis
