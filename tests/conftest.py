"""Shared pytest fixtures with deterministic fake Gemini service (NO live API calls)."""

from __future__ import annotations

from typing import Optional, Type, TypeVar

import pytest
from pydantic import BaseModel

from config import AppSettings
from models.schemas import (
    CandidateInfo,
    CertificationItem,
    ClassifiedRequirement,
    EducationItem,
    ExperienceItem,
    GeminiATSAssessment,
    JobDescriptionAnalysis,
    ProjectItem,
    QCIssue,
    QCReport,
    ResumeAnalysis,
    ResumeStructureReport,
    TailoredResume,
    TailoringAgentResponse,
    TailoringChangeMetadata,
)

T = TypeVar("T", bound=BaseModel)

SAMPLE_RESUME_TEXT = """
Jane Doe
Senior Backend Engineer
jane.doe@example.com | +1-555-010-2020 | Austin, TX | linkedin.com/in/janedoe | github.com/janedoe

SUMMARY
Backend software engineer with 5 years of experience building scalable Python REST APIs, microservices, and PostgreSQL data pipelines.

SKILLS
Technical Skills: Python, FastAPI, Django, PostgreSQL, Docker, AWS, Git, REST APIs, SQL, Redis
Soft Skills: Leadership, Communication, Mentoring

EXPERIENCE
Senior Software Engineer | Acme Cloud Inc.
Austin, TX | 2022 - Present
- Built high-throughput FastAPI microservices serving 2M daily requests with 99.95% uptime.
- Optimized PostgreSQL queries and Redis caching, cutting p95 latency by 42%.
- Containerized backend services using Docker and automated CI deployments.

Software Engineer | BrightData Systems
Dallas, TX | 2019 - 2022
- Developed Django REST APIs and ETL pipelines processing 500K records per day.
- Mentored 2 junior engineers and led weekly code reviews.

PROJECTS
TaskFlow API | Lead Developer | 2023
- Designed a distributed task scheduler using Python, FastAPI, and Redis.

EDUCATION
B.S. in Computer Science | University of Texas at Austin
2015 - 2019 | GPA: 3.8/4.0

CERTIFICATIONS
AWS Certified Developer – Associate | Amazon Web Services | 2023
"""

SAMPLE_JD_TEXT = """
Senior Python Backend Engineer — Nimbus AI
We are seeking a Senior Python Backend Engineer with 4+ years of experience building production APIs and distributed services.
Required Qualifications:
- Bachelor's degree in Computer Science or equivalent experience
- 4+ years of backend engineering experience in Python
Mandatory Skills: Python, FastAPI, PostgreSQL, Docker, REST APIs, Kubernetes
Preferred Skills: Redis, AWS, CI/CD, GraphQL
Responsibilities:
- Design and maintain scalable FastAPI microservices on cloud infrastructure
- Optimize database performance and caching strategies
- Collaborate with cross-functional teams and mentor engineers
"""


def build_sample_resume_analysis() -> ResumeAnalysis:
    return ResumeAnalysis(
        candidate_info=CandidateInfo(
            full_name="Jane Doe",
            headline="Senior Backend Engineer",
            email="jane.doe@example.com",
            phone="+1-555-010-2020",
            location="Austin, TX",
            linkedin="linkedin.com/in/janedoe",
            github="github.com/janedoe",
        ),
        professional_summary="Backend software engineer with 5 years of experience building scalable Python REST APIs.",
        technical_skills=["Python", "FastAPI", "Django", "PostgreSQL", "Docker", "AWS", "REST APIs", "SQL", "Redis"],
        soft_skills=["Leadership", "Communication", "Mentoring"],
        tools_and_frameworks=["FastAPI", "Django", "Docker", "Redis"],
        experience=[
            ExperienceItem(
                role="Senior Software Engineer",
                company="Acme Cloud Inc.",
                location="Austin, TX",
                start_date="2022",
                end_date="Present",
                bullets=[
                    "Built high-throughput FastAPI microservices serving 2M daily requests with 99.95% uptime.",
                    "Optimized PostgreSQL queries and Redis caching, cutting p95 latency by 42%.",
                ],
                technologies=["Python", "FastAPI", "PostgreSQL", "Redis", "Docker"],
            ),
            ExperienceItem(
                role="Software Engineer",
                company="BrightData Systems",
                location="Dallas, TX",
                start_date="2019",
                end_date="2022",
                bullets=[
                    "Developed Django REST APIs and ETL pipelines processing 500K records per day.",
                    "Mentored 2 junior engineers and led weekly code reviews.",
                ],
                technologies=["Python", "Django", "SQL"],
            ),
        ],
        education=[
            EducationItem(
                degree="B.S. in Computer Science",
                institution="University of Texas at Austin",
                start_date="2015",
                end_date="2019",
                gpa_or_honors="GPA: 3.8/4.0",
            )
        ],
        projects=[
            ProjectItem(
                name="TaskFlow API",
                role="Lead Developer",
                date="2023",
                bullets=["Designed a distributed task scheduler using Python, FastAPI, and Redis."],
                technologies=["Python", "FastAPI", "Redis"],
            )
        ],
        certifications=[
            CertificationItem(
                name="AWS Certified Developer – Associate",
                issuer="Amazon Web Services",
                date="2023",
            )
        ],
        structure=ResumeStructureReport(
            detected_sections=["Summary", "Skills", "Experience", "Projects", "Education", "Certifications"],
            section_order=["Summary", "Skills", "Experience", "Projects", "Education", "Certifications"],
            estimated_years_experience=5.0,
        ),
        strengths=["Strong quantified latency and traffic metrics."],
        missing_information=["No explicit Kubernetes experience mentioned."],
    )


def build_sample_jd_analysis() -> JobDescriptionAnalysis:
    return JobDescriptionAnalysis(
        job_title="Senior Python Backend Engineer",
        company="Nimbus AI",
        seniority_level="Senior",
        required_qualifications=[
            "Bachelor's degree in Computer Science",
            "4+ years of backend engineering experience in Python",
        ],
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "REST APIs", "Kubernetes"],
        preferred_skills=["Redis", "AWS", "CI/CD", "GraphQL"],
        technical_keywords=["Python", "FastAPI", "PostgreSQL", "Docker", "REST APIs", "Kubernetes", "microservices"],
        soft_skills=["Collaboration", "Mentoring"],
        responsibilities=[
            "Design and maintain scalable FastAPI microservices",
            "Optimize database performance and caching strategies",
            "Collaborate with cross-functional teams and mentor engineers",
        ],
        experience_requirements="4+ years of backend engineering experience",
        min_years_experience=4.0,
        ats_keywords=["Python", "FastAPI", "PostgreSQL", "Docker", "REST APIs", "Kubernetes", "Redis", "AWS", "microservices"],
        classified_requirements=[
            ClassifiedRequirement(requirement="Python & FastAPI", category="mandatory_skill", importance="critical"),
            ClassifiedRequirement(requirement="Kubernetes", category="mandatory_skill", importance="high"),
            ClassifiedRequirement(requirement="GraphQL", category="preferred_skill", importance="low"),
        ],
        role_focus_summary="Scalable Python microservices, database optimization, and mentoring.",
    )


def build_sample_tailored_resume() -> TailoredResume:
    return TailoredResume(
        candidate_info=CandidateInfo(
            full_name="Jane Doe",
            headline="Senior Python Backend Engineer",
            email="jane.doe@example.com",
            phone="+1-555-010-2020",
            location="Austin, TX",
            linkedin="linkedin.com/in/janedoe",
            github="github.com/janedoe",
        ),
        professional_summary=(
            "Senior Python Backend Engineer with 5+ years of experience designing scalable FastAPI microservices, "
            "REST APIs, and PostgreSQL data pipelines deployed in Docker containers."
        ),
        technical_skills=["Python", "FastAPI", "PostgreSQL", "Docker", "REST APIs", "Redis", "AWS", "Django", "SQL"],
        soft_skills=["Leadership", "Mentoring", "Communication"],
        experience=[
            ExperienceItem(
                role="Senior Software Engineer",
                company="Acme Cloud Inc.",
                location="Austin, TX",
                start_date="2022",
                end_date="Present",
                bullets=[
                    "Architected high-throughput FastAPI microservices serving 2M daily requests with 99.95% uptime.",
                    "Optimized PostgreSQL queries and Redis caching strategies, reducing p95 latency by 42%.",
                    "Containerized backend services with Docker and automated CI deployments.",
                ],
                technologies=["Python", "FastAPI", "PostgreSQL", "Redis", "Docker"],
            ),
            ExperienceItem(
                role="Software Engineer",
                company="BrightData Systems",
                location="Dallas, TX",
                start_date="2019",
                end_date="2022",
                bullets=[
                    "Built Django REST APIs and ETL pipelines processing 500K records daily.",
                    "Mentored 2 junior engineers and led weekly code reviews.",
                ],
                technologies=["Python", "Django", "SQL"],
            ),
        ],
        projects=[
            ProjectItem(
                name="TaskFlow API",
                role="Lead Developer",
                date="2023",
                bullets=["Engineered a distributed task scheduler using Python, FastAPI, and Redis."],
                technologies=["Python", "FastAPI", "Redis"],
            )
        ],
        education=[
            EducationItem(
                degree="B.S. in Computer Science",
                institution="University of Texas at Austin",
                start_date="2015",
                end_date="2019",
                gpa_or_honors="GPA: 3.8/4.0",
            )
        ],
        certifications=[
            CertificationItem(
                name="AWS Certified Developer – Associate",
                issuer="Amazon Web Services",
                date="2023",
            )
        ],
        achievements=["Cut p95 API latency by 42% on production PostgreSQL + Redis workloads."],
    )


class FakeGeminiService:
    """Deterministic fake Gemini client for offline unit & workflow testing."""

    def __init__(self, fail_models: Optional[set[str]] = None) -> None:
        self.model_name = "gemini-test-mock"
        self.fail_models = fail_models or set()
        self.calls: list[dict] = []

    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_model: Type[T],
        temperature: Optional[float] = None,
        agent_name: str = "GeminiService",
    ) -> T:
        name = response_model.__name__
        self.calls.append({"model": name, "agent_name": agent_name, "prompt": prompt, "system_instruction": system_instruction})
        if name in self.fail_models:
            raise RuntimeError(f"Simulated Gemini failure for {name}")

        if response_model is ResumeAnalysis:
            return build_sample_resume_analysis()  # type: ignore[return-value]
        if response_model is JobDescriptionAnalysis:
            return build_sample_jd_analysis()  # type: ignore[return-value]
        if response_model is TailoringAgentResponse:
            tailored = build_sample_tailored_resume()
            if "HUMAN EDITING INSTRUCTIONS" in prompt:
                tailored.professional_summary = (
                    "Revised: Senior Python Backend Engineer delivering reliable FastAPI microservices and PostgreSQL systems."
                )
            return TailoringAgentResponse(
                tailored_resume=tailored,
                change_metadata=TailoringChangeMetadata(
                    summary_of_changes=["Tightened summary and aligned bullet verbs with JD."],
                    keywords_incorporated=["FastAPI", "PostgreSQL", "Docker", "REST APIs", "microservices"],
                    missing_jd_requirements_not_added=["Kubernetes", "GraphQL"],
                ),
            )  # type: ignore[return-value]
        if response_model is QCReport:
            return QCReport(
                qc_score=91,
                overall_assessment="Accurate, clear, and well-aligned; no fabricated claims found.",
                passed_checks=["All metrics match ground truth", "No keyword stuffing"],
                issues=[
                    QCIssue(
                        id="qc_1",
                        category="clarity",
                        severity="low",
                        section="Experience",
                        description="Second bullet in BrightData role could emphasize collaboration.",
                        suggested_fix="Highlight cross-functional collaboration during code reviews.",
                    )
                ],
                general_suggestions=["Keep summary concise at 2 lines."],
            )  # type: ignore[return-value]
        if response_model is GeminiATSAssessment:
            return GeminiATSAssessment(
                qualitative_score=86,
                alignment_summary="Strong alignment on Python, FastAPI, PostgreSQL, Docker, and Redis.",
                strongest_matches=["FastAPI microservices", "PostgreSQL optimization", "AWS certification"],
                remaining_gaps=["Kubernetes (not in source resume)"],
                actionable_recommendations=["Keep Kubernetes off the resume unless gained through real experience."],
            )  # type: ignore[return-value]
        raise AssertionError(f"Unexpected response_model in FakeGeminiService: {name}")


@pytest.fixture
def fake_gemini() -> FakeGeminiService:
    return FakeGeminiService()


@pytest.fixture
def test_settings(tmp_path) -> AppSettings:
    return AppSettings(
        gemini_model="gemini-test-mock",
        gemini_temperature=0.2,
        gemini_connect_timeout_seconds=15,
        gemini_timeout_seconds=30,
        gemini_max_retries=2,
        gemini_retry_base_delay_seconds=0.1,
        gemini_retry_max_delay_seconds=1.0,
        gemini_max_concurrency=2,
        analysis_execution_mode="parallel",
        max_upload_size_mb=5,
        max_revisions=2,
        sqlite_db_path=tmp_path / "test_resume_tailor.db",
        log_level="INFO",
        affinda_base_url="https://api.affinda.com/v3",
        affinda_workspace_id="",
        rchilli_base_url="https://rest.rchilli.com/RChilliParser/Rchilli/parseResumeBinary",
        rchilli_sub_user_id="",
    )
