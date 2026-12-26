"""Pydantic v2 data schemas for Resume Tailor Agentic AI System v2.1.

Strictly separates:
A. Pure resume content (TailoredResume)
B. User comments, feedback, and editing instructions (UserInstruction / FeedbackNote)
C. QC findings, approvals, ATS reports, and agent execution statuses.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Execution Status
# ---------------------------------------------------------------------------


class AgentStatus(str, Enum):
    PENDING = "Pending"
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    SKIPPED = "Skipped"


class AgentExecutionRecord(BaseModel):
    agent_id: str
    display_name: str
    status: AgentStatus = AgentStatus.PENDING
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    duration_seconds: Optional[float] = None
    message: str = ""
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Document Processing
# ---------------------------------------------------------------------------


class ParsedDocument(BaseModel):
    filename: str
    file_type: Literal["pdf", "docx", "txt"]
    file_size_bytes: int
    raw_text: str
    page_count: int = 1
    word_count: int = 0
    detected_sections: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Shared Resume Building Blocks
# ---------------------------------------------------------------------------


class CandidateInfo(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin: str = ""
    github: str = ""
    portfolio: str = ""
    headline: str = ""


class ExperienceItem(BaseModel):
    role: str = ""
    company: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    bullets: List[str] = Field(default_factory=list)
    technologies: List[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    degree: str = ""
    institution: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    gpa_or_honors: str = ""
    coursework: List[str] = Field(default_factory=list)


class ProjectItem(BaseModel):
    name: str = ""
    role: str = ""
    date: str = ""
    link: str = ""
    description: str = ""
    bullets: List[str] = Field(default_factory=list)
    technologies: List[str] = Field(default_factory=list)


class CertificationItem(BaseModel):
    name: str = ""
    issuer: str = ""
    date: str = ""
    credential_id: str = ""


# ---------------------------------------------------------------------------
# Agent 1: Resume Analyzer Output
# ---------------------------------------------------------------------------


class ResumeStructureReport(BaseModel):
    detected_sections: List[str] = Field(default_factory=list)
    section_order: List[str] = Field(default_factory=list)
    formatting_notes: List[str] = Field(default_factory=list)
    estimated_years_experience: Optional[float] = None
    ats_readiness_observations: List[str] = Field(default_factory=list)


class ResumeAnalysis(BaseModel):
    candidate_info: CandidateInfo = Field(default_factory=CandidateInfo)
    professional_summary: str = ""
    technical_skills: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    tools_and_frameworks: List[str] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)
    education: List[EducationItem] = Field(default_factory=list)
    projects: List[ProjectItem] = Field(default_factory=list)
    certifications: List[CertificationItem] = Field(default_factory=list)
    achievements: List[str] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=list)
    structure: ResumeStructureReport = Field(default_factory=ResumeStructureReport)
    missing_information: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    improvement_opportunities: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Agent 2: Job Description Analyzer Output
# ---------------------------------------------------------------------------


class ClassifiedRequirement(BaseModel):
    requirement: str
    category: Literal[
        "mandatory_skill",
        "preferred_skill",
        "qualification",
        "experience",
        "responsibility",
        "soft_skill",
        "certification",
    ] = "mandatory_skill"
    importance: Literal["critical", "high", "medium", "low"] = "high"


class JobDescriptionAnalysis(BaseModel):
    job_title: str = ""
    company: str = ""
    seniority_level: str = ""
    employment_type: str = ""
    location_or_remote: str = ""
    required_qualifications: List[str] = Field(default_factory=list)
    preferred_qualifications: List[str] = Field(default_factory=list)
    mandatory_skills: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    technical_keywords: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    responsibilities: List[str] = Field(default_factory=list)
    experience_requirements: str = ""
    min_years_experience: Optional[float] = None
    ats_keywords: List[str] = Field(default_factory=list)
    classified_requirements: List[ClassifiedRequirement] = Field(default_factory=list)
    role_focus_summary: str = ""


# ---------------------------------------------------------------------------
# Agent 3: Resume Tailoring Output (PURE RESUME CONTENT ONLY)
# ---------------------------------------------------------------------------


class TailoredResume(BaseModel):
    """Pure, export-safe resume content. Must NEVER contain comments or QC notes."""

    candidate_info: CandidateInfo = Field(default_factory=CandidateInfo)
    professional_summary: str = ""
    technical_skills: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)
    education: List[EducationItem] = Field(default_factory=list)
    projects: List[ProjectItem] = Field(default_factory=list)
    certifications: List[CertificationItem] = Field(default_factory=list)
    achievements: List[str] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=list)
    section_order: List[str] = Field(
        default_factory=lambda: [
            "Summary",
            "Skills",
            "Experience",
            "Projects",
            "Education",
            "Certifications",
            "Achievements",
        ]
    )

    def to_plain_text(self) -> str:
        """Render clean ATS-friendly plain text containing ONLY resume content."""
        lines: List[str] = []
        info = self.candidate_info
        if info.full_name:
            lines.append(info.full_name)
        if info.headline:
            lines.append(info.headline)
        contact_parts = [
            p for p in (info.email, info.phone, info.location, info.linkedin, info.github, info.portfolio) if p
        ]
        if contact_parts:
            lines.append(" | ".join(contact_parts))
        lines.append("")

        def add_heading(title: str) -> None:
            lines.append(title.upper())
            lines.append("-" * len(title))

        section_map = {
            "Summary": lambda: self._render_summary(lines, add_heading),
            "Skills": lambda: self._render_skills(lines, add_heading),
            "Experience": lambda: self._render_experience(lines, add_heading),
            "Projects": lambda: self._render_projects(lines, add_heading),
            "Education": lambda: self._render_education(lines, add_heading),
            "Certifications": lambda: self._render_certifications(lines, add_heading),
            "Achievements": lambda: self._render_achievements(lines, add_heading),
        }

        rendered: set[str] = set()
        for section in self.section_order:
            fn = section_map.get(section)
            if fn:
                fn()
                rendered.add(section)
        for section, fn in section_map.items():
            if section not in rendered:
                fn()

        if self.languages:
            add_heading("Languages")
            lines.append(", ".join(self.languages))
            lines.append("")

        return "\n".join(lines).strip()

    def _render_summary(self, lines: List[str], add_heading) -> None:
        if self.professional_summary.strip():
            add_heading("Professional Summary")
            lines.append(self.professional_summary.strip())
            lines.append("")

    def _render_skills(self, lines: List[str], add_heading) -> None:
        if self.technical_skills or self.soft_skills:
            add_heading("Skills")
            if self.technical_skills:
                lines.append("Technical Skills: " + ", ".join(self.technical_skills))
            if self.soft_skills:
                lines.append("Soft Skills: " + ", ".join(self.soft_skills))
            lines.append("")

    def _render_experience(self, lines: List[str], add_heading) -> None:
        if self.experience:
            add_heading("Experience")
            for exp in self.experience:
                title = " | ".join(p for p in (exp.role, exp.company) if p)
                if title:
                    lines.append(title)
                meta = " | ".join(
                    p
                    for p in (
                        exp.location,
                        f"{exp.start_date} - {exp.end_date}".strip(" -"),
                    )
                    if p
                )
                if meta:
                    lines.append(meta)
                for b in exp.bullets:
                    if b.strip():
                        lines.append(f"- {b.strip()}")
                if exp.technologies:
                    lines.append("Technologies: " + ", ".join(exp.technologies))
                lines.append("")

    def _render_projects(self, lines: List[str], add_heading) -> None:
        if self.projects:
            add_heading("Projects")
            for proj in self.projects:
                header = " | ".join(p for p in (proj.name, proj.role, proj.date) if p)
                if header:
                    lines.append(header)
                if proj.link:
                    lines.append(proj.link)
                if proj.description.strip():
                    lines.append(proj.description.strip())
                for b in proj.bullets:
                    if b.strip():
                        lines.append(f"- {b.strip()}")
                if proj.technologies:
                    lines.append("Technologies: " + ", ".join(proj.technologies))
                lines.append("")

    def _render_education(self, lines: List[str], add_heading) -> None:
        if self.education:
            add_heading("Education")
            for edu in self.education:
                header = " | ".join(p for p in (edu.degree, edu.institution) if p)
                if header:
                    lines.append(header)
                meta = " | ".join(
                    p
                    for p in (
                        edu.location,
                        f"{edu.start_date} - {edu.end_date}".strip(" -"),
                        edu.gpa_or_honors,
                    )
                    if p
                )
                if meta:
                    lines.append(meta)
                if edu.coursework:
                    lines.append("Relevant Coursework: " + ", ".join(edu.coursework))
                lines.append("")

    def _render_certifications(self, lines: List[str], add_heading) -> None:
        if self.certifications:
            add_heading("Certifications")
            for cert in self.certifications:
                parts = [p for p in (cert.name, cert.issuer, cert.date, cert.credential_id) if p]
                if parts:
                    lines.append("- " + " | ".join(parts))
            lines.append("")

    def _render_achievements(self, lines: List[str], add_heading) -> None:
        if self.achievements:
            add_heading("Achievements")
            for item in self.achievements:
                if item.strip():
                    lines.append(f"- {item.strip()}")
            lines.append("")


class TailoringChangeMetadata(BaseModel):
    """Internal metadata produced by Agent 3 (stored SEPARATELY from TailoredResume)."""

    summary_of_changes: List[str] = Field(default_factory=list)
    keywords_incorporated: List[str] = Field(default_factory=list)
    missing_jd_requirements_not_added: List[str] = Field(default_factory=list)
    non_fabrication_confirmation: str = (
        "Only facts supported by the source resume were used; unsupported JD requirements were excluded."
    )


class TailoringAgentResponse(BaseModel):
    """Structured JSON returned by Agent 3 (immediately split into content vs metadata)."""

    tailored_resume: TailoredResume
    change_metadata: TailoringChangeMetadata = Field(default_factory=TailoringChangeMetadata)


# ---------------------------------------------------------------------------
# Independent User Comments / Instructions (Structure B - NEVER in Resume)
# ---------------------------------------------------------------------------


class UserFeedbackItem(BaseModel):
    id: str
    stage: Literal["initial_review", "qc_review", "final_review"]
    instruction: str
    target_section: str = "General"
    created_at: str = Field(default_factory=utc_now_iso)
    sent_to_agent3: bool = False


class DraftVersion(BaseModel):
    version_number: int
    version_label: str
    source: Literal[
        "agent3_initial",
        "manual_edit",
        "agent3_revision",
        "agent3_qc_revision",
        "approved_frozen",
    ]
    resume_content: TailoredResume
    change_notes: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    is_frozen: bool = False
    approved_version_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Agent 4: Optional Gemini Quality Checker Output
# ---------------------------------------------------------------------------


class QCIssue(BaseModel):
    id: str
    category: Literal[
        "grammar",
        "spelling",
        "accuracy",
        "clarity",
        "tone",
        "unsupported_claim",
        "repetition",
        "keyword_stuffing",
        "formatting",
    ]
    severity: Literal["high", "medium", "low"] = "medium"
    section: str = "General"
    description: str
    suggested_fix: str
    decision: Literal["pending", "accepted", "rejected"] = "pending"


class QCReport(BaseModel):
    qc_score: int = Field(ge=0, le=100)
    overall_assessment: str = ""
    passed_checks: List[str] = Field(default_factory=list)
    issues: List[QCIssue] = Field(default_factory=list)
    general_suggestions: List[str] = Field(default_factory=list)
    evaluated_at: str = Field(default_factory=utc_now_iso)

    @field_validator("qc_score")
    @classmethod
    def clamp_score(cls, value: int) -> int:
        return max(0, min(100, int(value)))


# ---------------------------------------------------------------------------
# Human Approval Record
# ---------------------------------------------------------------------------


class ApprovalRecord(BaseModel):
    approved_version_id: str
    version_number: int
    approved_at: str
    approved_by: str = "Human Reviewer"
    content_sha256: str
    is_frozen: bool = True
    reviewer_note: str = ""  # Stored strictly outside resume content


# ---------------------------------------------------------------------------
# Agent 5: Advanced ATS Evaluation Output
# ---------------------------------------------------------------------------


class CustomATSScoreBreakdown(BaseModel):
    overall_score: float = Field(ge=0.0, le=100.0)
    keyword_coverage_score: float = Field(ge=0.0, le=100.0)
    skills_match_score: float = Field(ge=0.0, le=100.0)
    experience_relevance_score: float = Field(ge=0.0, le=100.0)
    qualification_match_score: float = Field(ge=0.0, le=100.0)
    section_structure_score: float = Field(ge=0.0, le=100.0)
    formatting_compatibility_score: float = Field(ge=0.0, le=100.0)
    matched_keywords: List[str] = Field(default_factory=list)
    missing_keywords: List[str] = Field(default_factory=list)
    matched_mandatory_skills: List[str] = Field(default_factory=list)
    missing_mandatory_skills: List[str] = Field(default_factory=list)
    matched_preferred_skills: List[str] = Field(default_factory=list)
    missing_preferred_skills: List[str] = Field(default_factory=list)
    formatting_checks: Dict[str, bool] = Field(default_factory=dict)
    improvement_suggestions: List[str] = Field(default_factory=list)
    disclaimer: str = (
        "ESTIMATED custom Python ATS compatibility score only. "
        "This does NOT represent a proprietary employer ATS score (e.g., Workday, Taleo, Greenhouse)."
    )


class ExternalATSResult(BaseModel):
    provider: str
    configured: bool
    executed: bool
    success: bool = False
    estimated_score: Optional[float] = None
    parsed_skills_count: Optional[int] = None
    summary: str = ""
    raw_highlights: Dict[str, str] = Field(default_factory=dict)
    error: Optional[str] = None


class GeminiATSAssessment(BaseModel):
    qualitative_score: int = Field(ge=0, le=100)
    alignment_summary: str = ""
    strongest_matches: List[str] = Field(default_factory=list)
    remaining_gaps: List[str] = Field(default_factory=list)
    actionable_recommendations: List[str] = Field(default_factory=list)
    disclaimer: str = (
        "AI-assisted qualitative evaluation generated by Gemini; "
        "distinct from the deterministic custom ATS engine and external ATS APIs."
    )


class FinalATSReport(BaseModel):
    approved_version_id: str
    evaluated_at: str = Field(default_factory=utc_now_iso)
    custom_ats: CustomATSScoreBreakdown
    external_ats_results: List[ExternalATSResult] = Field(default_factory=list)
    gemini_assessment: Optional[GeminiATSAssessment] = None
    gemini_assessment_error: Optional[str] = None
    evaluation_sources: List[str] = Field(default_factory=list)
