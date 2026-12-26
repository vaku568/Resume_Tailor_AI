"""End-to-end LangGraph workflow tests covering branching, QC skip/run, revisions, limits, and freeze."""

from __future__ import annotations

from graph.workflow import ResumeTailorWorkflow
from models.schemas import AgentStatus
from tests.conftest import FakeGeminiService, SAMPLE_JD_TEXT, SAMPLE_RESUME_TEXT


def test_full_workflow_skip_qc_to_approval_and_exports(test_settings, fake_gemini):
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=fake_gemini)
    sid = "wf-skip-qc"

    # 1. Start -> pauses at initial_review
    state1 = wf.start(session_id=sid, resume_text_input=SAMPLE_RESUME_TEXT, job_description_text=SAMPLE_JD_TEXT)
    assert state1["current_resume"] is not None
    assert state1["is_approved"] is False
    assert state1["ats_report"] is None  # ATS strictly NOT executed before approval

    # 2. Skip QC -> pauses at human_review
    state2 = wf.resume(
        session_id=sid,
        payload={
            "action": "skip_qc",
            "instructions": [{"target_section": "Summary", "instruction": "KEEP_OUT_OF_RESUME"}],
        },
    )
    assert state2["qc_skipped"] is True
    assert state2["agent_statuses"]["agent_4_quality_checker"]["status"] == AgentStatus.SKIPPED.value
    assert state2["ats_report"] is None
    assert "KEEP_OUT_OF_RESUME" not in str(state2["current_resume"])

    # 3. Approve -> freezes -> runs Agent 5 -> generates DOCX & PDF
    state3 = wf.resume(
        session_id=sid,
        payload={"action": "approve", "reviewer_note": "PRIVATE_APPROVAL_NOTE"},
    )
    assert state3["is_approved"] is True
    assert state3["approval_record"]["approved_version_id"].startswith("APR-")
    assert state3["ats_report"] is not None
    assert state3["exports_ready"] is True
    assert state3["generated_files"]["docx_size_bytes"] > 1000
    assert state3["generated_files"]["pdf_size_bytes"] > 1000
    assert "PRIVATE_APPROVAL_NOTE" not in str(state3["approved_resume"])


def test_workflow_with_qc_and_revision_limit(test_settings, fake_gemini):
    test_settings = test_settings.__class__(**{**test_settings.__dict__, "max_revisions": 1})
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=fake_gemini)
    sid = "wf-qc-limit"

    wf.start(session_id=sid, resume_text_input=SAMPLE_RESUME_TEXT, job_description_text=SAMPLE_JD_TEXT)
    state_qc = wf.resume(session_id=sid, payload={"action": "run_qc"})
    assert state_qc["qc_report"] is not None
    assert state_qc["agent_statuses"]["agent_4_quality_checker"]["status"] == AgentStatus.COMPLETED.value

    # Revision 1 allowed
    state_rev1 = wf.resume(
        session_id=sid,
        payload={
            "action": "revise_final",
            "instructions": [{"target_section": "Summary", "instruction": "Tighten wording"}],
        },
    )
    assert state_rev1["revision_count"] == 1
    assert state_rev1["revision_limit_reached"] is True

    # Revision 2 blocked cleanly by max_revisions=1
    state_blocked = wf.resume(
        session_id=sid,
        payload={
            "action": "revise_final",
            "instructions": [{"target_section": "Summary", "instruction": "Try again"}],
        },
    )
    assert state_blocked["revision_count"] == 1
    assert "limit" in (state_blocked.get("error_message") or "").lower()

    # Still able to approve
    state_done = wf.resume(session_id=sid, payload={"action": "approve"})
    assert state_done["is_approved"] is True
    assert state_done["exports_ready"] is True


def test_upstream_failure_stops_before_tailoring(test_settings):
    failing = FakeGeminiService(fail_models={"ResumeAnalysis"})
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=failing)
    state = wf.start(session_id="wf-fail", resume_text_input=SAMPLE_RESUME_TEXT, job_description_text=SAMPLE_JD_TEXT)
    assert state["agent_statuses"]["agent_1_resume_analyzer"]["status"] == AgentStatus.FAILED.value
    assert state["agent_statuses"]["agent_3_resume_tailor"]["status"] == AgentStatus.SKIPPED.value
    assert state["current_resume"] is None
