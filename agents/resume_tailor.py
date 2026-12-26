"""Agent 3: Resume Tailoring Agent.

Compares the analyzed resume against the job description and produces an optimized,
honest, ATS-friendly resume WITHOUT fabricating any candidate facts.

Also handles instruction-guided revisions where user comments/instructions are
passed strictly as directives — NEVER inserted verbatim as resume prose.
"""

from __future__ import annotations

import json
from typing import List, Optional

from models.schemas import (
    JobDescriptionAnalysis,
    ResumeAnalysis,
    TailoredResume,
    TailoringAgentResponse,
    UserFeedbackItem,
)
from services.gemini_service import GeminiService, get_gemini_service
from services.logger import get_logger

logger = get_logger(__name__)

SYSTEM_INSTRUCTION = """You are Agent 3 — a truthful, senior Resume Tailoring Specialist.
Your job is to tailor the candidate's resume to align clearly with the target job description
while maintaining 100% factual integrity.

NON-NEGOTIABLE INTEGRITY RULES:
1. NEVER fabricate, exaggerate, or invent candidate experience, companies, job titles, dates,
   degrees, technical skills, tools, certifications, metrics, numbers, or achievements.
2. Only add a keyword from the job description if it is genuinely supported by the source resume
   (or a direct phrasing/acronym equivalent of something the candidate demonstrably did).
3. If a mandatory JD skill or certification is missing from the candidate's source resume, DO NOT
   add it to `tailored_resume` — list it in `change_metadata.missing_jd_requirements_not_added`.
4. User editing instructions and QC suggestions are DIRECTIVES telling you HOW to edit.
   NEVER paste user comments, reviewer notes, meta-instructions, or QC feedback into `tailored_resume`.
5. Keep language crisp, action-oriented, professional, and ATS-friendly (no tables, emojis, or fluff).
6. Output valid JSON matching `TailoringAgentResponse` with `tailored_resume` completely clean
   and `change_metadata` kept separate.
"""


def _format_instructions(instructions: List[UserFeedbackItem]) -> str:
    if not instructions:
        return "None provided."
    lines = []
    for idx, item in enumerate(instructions, start=1):
        lines.append(
            f"{idx}. [Stage: {item.stage} | Section: {item.target_section}] {item.instruction.strip()}"
        )
    return "\n".join(lines)


class ResumeTailoringAgent:
    """Tailors and revises resumes using Gemini while enforcing strict non-fabrication."""

    agent_id = "agent_3_resume_tailor"
    display_name = "Agent 3 — Resume Tailoring Agent"

    def __init__(self, gemini_service: Optional[GeminiService] = None) -> None:
        self.gemini = gemini_service or get_gemini_service()

    def tailor_initial(
        self,
        *,
        resume_analysis: ResumeAnalysis,
        jd_analysis: JobDescriptionAnalysis,
        raw_resume_text: str,
    ) -> TailoringAgentResponse:
        """Generate the initial tailored resume from Agent 1 & Agent 2 outputs."""
        prompt = (
            "Create the initial tailored resume aligning the candidate's REAL background with the target JD.\n"
            "Tasks:\n"
            "- Write a sharper, role-aligned professional summary using only supported facts.\n"
            "- Optimize experience and project bullet points with strong action verbs and clarity.\n"
            "- Surface relevant supported skills/keywords naturally without keyword stuffing.\n"
            "- Organize sections logically for ATS readability.\n"
            "- Preserve all contact details, employers, dates, institutions, and certifications faithfully.\n"
            "- Put any unsupported JD requirements into `change_metadata.missing_jd_requirements_not_added`.\n\n"
            "=== ORIGINAL RESUME TEXT (GROUND TRUTH) ===\n"
            f"{raw_resume_text.strip()}\n\n"
            "=== AGENT 1 RESUME ANALYSIS (JSON) ===\n"
            f"{json.dumps(resume_analysis.model_dump(), indent=2)}\n\n"
            "=== AGENT 2 JOB DESCRIPTION ANALYSIS (JSON) ===\n"
            f"{json.dumps(jd_analysis.model_dump(), indent=2)}\n"
        )
        logger.info("Running %s (initial tailoring).", self.display_name)
        result = self.gemini.generate_structured(
            prompt=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            response_model=TailoringAgentResponse,
            temperature=0.25,
            agent_name=f"{self.display_name} (initial)",
        )
        logger.info(
            "Completed initial tailoring (changes=%d, missing_not_added=%d).",
            len(result.change_metadata.summary_of_changes),
            len(result.change_metadata.missing_jd_requirements_not_added),
        )
        return result

    def revise(
        self,
        *,
        current_resume: TailoredResume,
        resume_analysis: ResumeAnalysis,
        jd_analysis: JobDescriptionAnalysis,
        raw_resume_text: str,
        instructions: List[UserFeedbackItem],
        accepted_qc_fixes: Optional[List[str]] = None,
    ) -> TailoringAgentResponse:
        """Revise the current resume draft using separate user instructions and/or accepted QC fixes."""
        qc_block = (
            "\n".join(f"- {fix.strip()}" for fix in accepted_qc_fixes if fix.strip())
            if accepted_qc_fixes
            else "None provided."
        )

        prompt = (
            "Revise the CURRENT RESUME DRAFT according to the human instructions and accepted QC fixes below.\n"
            "CRITICAL RULES:\n"
            "- Treat the instructions and QC fixes strictly as editing guidance — NEVER copy comments or notes into the resume.\n"
            "- Verify every factual claim against the ORIGINAL RESUME TEXT (ground truth). Do not fabricate anything.\n"
            "- If a user asks to add a skill or credential not supported by the source resume, do NOT invent it; "
            "instead explain that it was not added in `change_metadata.missing_jd_requirements_not_added`.\n"
            "- Keep all unchanged sections accurate and intact.\n\n"
            "=== CURRENT RESUME DRAFT (JSON) ===\n"
            f"{json.dumps(current_resume.model_dump(), indent=2)}\n\n"
            "=== HUMAN EDITING INSTRUCTIONS (DIRECTIVES ONLY — DO NOT INSERT AS RESUME TEXT) ===\n"
            f"{_format_instructions(instructions)}\n\n"
            "=== ACCEPTED QC CORRECTIONS (DIRECTIVES ONLY — DO NOT INSERT AS RESUME TEXT) ===\n"
            f"{qc_block}\n\n"
            "=== ORIGINAL RESUME TEXT (GROUND TRUTH) ===\n"
            f"{raw_resume_text.strip()}\n\n"
            "=== TARGET JOB DESCRIPTION ANALYSIS (JSON) ===\n"
            f"{json.dumps(jd_analysis.model_dump(), indent=2)}\n\n"
            "=== AGENT 1 RESUME ANALYSIS (JSON) ===\n"
            f"{json.dumps(resume_analysis.model_dump(), indent=2)}\n"
        )
        logger.info(
            "Running %s (revision with %d instruction(s) and %d QC fix(es)).",
            self.display_name,
            len(instructions),
            len(accepted_qc_fixes or []),
        )
        result = self.gemini.generate_structured(
            prompt=prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            response_model=TailoringAgentResponse,
            temperature=0.2,
            agent_name=f"{self.display_name} (revision)",
        )
        logger.info(
            "Completed revision (changes=%d).",
            len(result.change_metadata.summary_of_changes),
        )
        return result
