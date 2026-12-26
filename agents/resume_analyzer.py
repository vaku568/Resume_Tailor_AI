"""Agent 1: Resume Analyzer.

Extracts structured facts from the candidate's uploaded resume without inventing
any missing information.
"""

from __future__ import annotations

from typing import Optional

from models.schemas import ResumeAnalysis
from services.gemini_service import GeminiService, get_gemini_service
from services.logger import get_logger

logger = get_logger(__name__)

SYSTEM_INSTRUCTION = """You are Agent 1 — an expert Resume Analyzer.
Analyze the candidate's raw resume text and produce structured JSON matching the schema.

STRICT RULES:
1. Extract ONLY facts explicitly present in the resume text.
2. NEVER invent, assume, or fabricate skills, companies, dates, degrees, metrics, certifications, or achievements.
3. If a field is not present in the resume, leave it empty ("" or []) and note the gap in `missing_information`.
4. Clearly separate technical skills, soft skills, and tools/frameworks.
5. Analyze resume structure, section order, formatting notes, and ATS readiness observations.
6. Provide objective strengths and improvement opportunities grounded in the actual resume text.
"""


class ResumeAnalyzerAgent:
    """Analyzes a parsed resume into a structured ResumeAnalysis JSON object."""

    agent_id = "agent_1_resume_analyzer"
    display_name = "Agent 1 — Resume Analyzer"

    def __init__(self, gemini_service: Optional[GeminiService] = None) -> None:
        self.gemini = gemini_service or get_gemini_service()

    def run(self, resume_text: str) -> ResumeAnalysis:
        if not resume_text or len(resume_text.strip()) < 30:
            raise ValueError("Resume text is empty or too short for analysis.")

        prompt = (
            "Analyze the following resume text and return the complete structured ResumeAnalysis JSON.\n"
            "Remember: do NOT invent or extrapolate unsupported information.\n\n"
            "--- RESUME TEXT START ---\n"
            f"{resume_text.strip()}\n"
            "--- RESUME TEXT END ---"
        )
        logger.info("Running %s.", self.display_name)
        analysis = self.gemini.generate_structured(
            prompt=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            response_model=ResumeAnalysis,
            temperature=0.1,
            agent_name=self.display_name,
        )
        logger.info(
            "Completed %s (skills=%d, experience=%d, projects=%d).",
            self.display_name,
            len(analysis.technical_skills),
            len(analysis.experience),
            len(analysis.projects),
        )
        return analysis
