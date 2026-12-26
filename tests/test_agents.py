"""Independent unit tests for all five AI agents (mocked Gemini)."""

from __future__ import annotations

import pytest

from agents.ats_evaluator import ATSEvaluatorAgent, ApprovalRequiredError
from agents.job_analyzer import JobDescriptionAnalyzerAgent
from agents.quality_checker import QualityCheckerAgent
from agents.resume_analyzer import ResumeAnalyzerAgent
from agents.resume_tailor import ResumeTailoringAgent
from models.schemas import ApprovalRecord, UserFeedbackItem
from tests.conftest import (
    SAMPLE_JD_TEXT,
    SAMPLE_RESUME_TEXT,
    build_sample_jd_analysis,
    build_sample_resume_analysis,
    build_sample_tailored_resume,
)


def test_agent1_resume_analyzer(fake_gemini):
    agent = ResumeAnalyzerAgent(fake_gemini)
    result = agent.run(SAMPLE_RESUME_TEXT)
    assert result.candidate_info.full_name == "Jane Doe"
    assert "Python" in result.technical_skills


def test_agent2_job_analyzer(fake_gemini):
    agent = JobDescriptionAnalyzerAgent(fake_gemini)
    result = agent.run(SAMPLE_JD_TEXT)
    assert result.job_title == "Senior Python Backend Engineer"
    assert len(result.classified_requirements) >= 1


def test_agent3_tailor_and_revise_keep_instructions_separate(fake_gemini):
    agent = ResumeTailoringAgent(fake_gemini)
    initial = agent.tailor_initial(
        resume_analysis=build_sample_resume_analysis(),
        jd_analysis=build_sample_jd_analysis(),
        raw_resume_text=SAMPLE_RESUME_TEXT,
    )
    assert "Kubernetes" in initial.change_metadata.missing_jd_requirements_not_added
    assert "Kubernetes" not in initial.tailored_resume.technical_skills

    secret_instruction = "DO_NOT_INSERT_THIS_COMMENT_INTO_RESUME"
    revised = agent.revise(
        current_resume=initial.tailored_resume,
        resume_analysis=build_sample_resume_analysis(),
        jd_analysis=build_sample_jd_analysis(),
        raw_resume_text=SAMPLE_RESUME_TEXT,
        instructions=[UserFeedbackItem(id="fb1", stage="initial_review", instruction=secret_instruction)],
        accepted_qc_fixes=["Clarify collaboration"],
    )
    # Prompt carried directive clearly marked as directives only
    last_prompt = fake_gemini.calls[-1]["prompt"]
    assert "DO NOT INSERT AS RESUME TEXT" in last_prompt
    assert secret_instruction not in revised.tailored_resume.to_plain_text()


def test_agent4_quality_checker(fake_gemini):
    agent = QualityCheckerAgent(fake_gemini)
    report = agent.run(
        tailored_resume=build_sample_tailored_resume(),
        raw_resume_text=SAMPLE_RESUME_TEXT,
        jd_analysis=build_sample_jd_analysis(),
    )
    assert 0 <= report.qc_score <= 100
    assert all(i.decision == "pending" for i in report.issues)


def test_agent5_blocked_without_approval(test_settings, fake_gemini):
    agent = ATSEvaluatorAgent(settings=test_settings, gemini_service=fake_gemini)
    with pytest.raises(ApprovalRequiredError):
        agent.run(
            approved_resume=build_sample_tailored_resume(),
            approval_record=None,
            jd_analysis=build_sample_jd_analysis(),
        )


def test_agent5_runs_after_approval(test_settings, fake_gemini):
    agent = ATSEvaluatorAgent(settings=test_settings, gemini_service=fake_gemini)
    record = ApprovalRecord(
        approved_version_id="APR-TEST1234",
        version_number=2,
        approved_at="2026-12-24T12:00:00+00:00",
        content_sha256="abc123",
        is_frozen=True,
    )
    report = agent.run(
        approved_resume=build_sample_tailored_resume(),
        approval_record=record,
        jd_analysis=build_sample_jd_analysis(),
        include_gemini_assessment=True,
    )
    assert report.approved_version_id == "APR-TEST1234"
    assert report.custom_ats.overall_score > 0
    assert report.gemini_assessment is not None
    assert "ESTIMATED" in report.custom_ats.disclaimer
