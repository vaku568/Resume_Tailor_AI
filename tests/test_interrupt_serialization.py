"""Regression tests for LangGraph Interrupt extraction, JSON serialization, SQLite persistence, and checkpoint resume."""

from __future__ import annotations

import json

from langgraph.types import Interrupt

from graph.workflow import ResumeTailorWorkflow, extract_interrupt_info
from models.schemas import AgentStatus, TailoredResume
from services.database import DatabaseService
from tests.conftest import SAMPLE_JD_TEXT, SAMPLE_RESUME_TEXT


def test_extract_interrupt_info_strips_raw_interrupt_object():
    raw = {
        "session_id": "s-intr",
        "current_stage": "initial_review",
        "__interrupt__": (
            Interrupt(
                value={
                    "interrupt_type": "initial_review",
                    "message": "Review draft",
                    "current_version_number": 1,
                },
                id="intr-123",
            ),
        ),
    }
    clean, info = extract_interrupt_info(raw)
    assert "__interrupt__" not in clean
    assert clean["is_interrupted"] is True
    assert info is not None
    assert info["interrupt_type"] == "initial_review"
    assert info["interrupt_id"] == "intr-123"
    assert info["current_version_number"] == 1
    # Must serialize strictly to JSON with no default=str hack
    dumped = json.dumps(clean)
    assert "initial_review" in dumped


def test_database_save_workflow_state_handles_raw_interrupt_defensively(tmp_path):
    db = DatabaseService(tmp_path / "intr.sqlite")
    raw = {
        "session_id": "db-intr",
        "parsed_document": {"filename": "resume.pdf"},
        "jd_analysis": {"job_title": "Engineer"},
        "__interrupt__": (Interrupt(value={"interrupt_type": "initial_review"}),),
    }
    db.save_workflow_state("db-intr", raw)
    loaded = db.load_workflow_state("db-intr")
    assert loaded is not None
    assert "__interrupt__" not in loaded
    assert loaded["parsed_document"]["filename"] == "resume.pdf"


def test_full_sequential_checkpoint_interrupt_db_persistence_cycle(test_settings, fake_gemini):
    """Exact real-world app flow: sequential start -> SQLite JSON save -> edit/revision -> QC -> final review -> approve -> ATS -> exports."""
    db = DatabaseService(test_settings.sqlite_db_path)
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=fake_gemini)
    sid = "e2e-interrupt-db"

    # 1. Sequential start pauses cleanly at initial_review with NO raw Interrupt object
    s1 = wf.start(
        session_id=sid,
        resume_text_input=SAMPLE_RESUME_TEXT,
        job_description_text=SAMPLE_JD_TEXT,
        execution_mode="sequential",
    )
    assert "__interrupt__" not in s1
    assert s1["is_interrupted"] is True
    assert s1["pending_interrupt"]["interrupt_type"] == "initial_review"
    assert s1["current_resume"] is not None
    assert s1["ats_report"] is None
    # Strictly JSON-serializable into SQLite
    json.dumps(s1)
    db.save_workflow_state(sid, s1)

    # Checkpointer genuinely holds the paused Interrupt snapshot
    snap1 = wf.get_state_snapshot(sid)
    assert snap1.tasks and snap1.tasks[0].interrupts

    # 2. Manual edit + separate instruction -> revise_initial -> returns to initial_review interrupt
    edited = TailoredResume.model_validate(s1["current_resume"])
    edited.professional_summary = "Manually edited summary by human reviewer."
    s2 = wf.resume(
        session_id=sid,
        payload={
            "action": "revise_initial",
            "updated_resume": edited.model_dump(),
            "instructions": [{"target_section": "Summary", "instruction": "KEEP_COMMENT_SEPARATE"}],
        },
    )
    assert "__interrupt__" not in s2
    assert s2["is_interrupted"] is True
    assert s2["pending_interrupt"]["interrupt_type"] == "initial_review"
    assert "KEEP_COMMENT_SEPARATE" not in str(s2["current_resume"])
    assert s2["ats_report"] is None
    db.save_workflow_state(sid, s2)

    # 3. Select optional Gemini QC (Agent 4) -> pauses at human_review interrupt
    s3 = wf.resume(session_id=sid, payload={"action": "run_qc"})
    assert "__interrupt__" not in s3
    assert s3["is_interrupted"] is True
    assert s3["pending_interrupt"]["interrupt_type"] == "human_review"
    assert s3["agent_statuses"]["agent_4_quality_checker"]["status"] == AgentStatus.COMPLETED.value
    assert s3["qc_report"] is not None
    assert s3["ats_report"] is None
    db.save_workflow_state(sid, s3)

    # 4. Approve -> freezes -> runs Agent 5 ATS -> generates DOCX/PDF (no longer interrupted!)
    s4 = wf.resume(session_id=sid, payload={"action": "approve", "reviewer_note": "PRIVATE_NOTE"})
    assert "__interrupt__" not in s4
    assert s4["is_interrupted"] is False
    assert s4["pending_interrupt"] is None
    assert s4["is_approved"] is True
    assert s4["ats_report"] is not None
    assert s4["exports_ready"] is True
    db.save_workflow_state(sid, s4)

    loaded_final = db.load_workflow_state(sid)
    assert loaded_final is not None
    assert loaded_final["is_approved"] is True
    assert loaded_final["exports_ready"] is True


def test_skip_qc_interrupt_db_persistence_cycle(test_settings, fake_gemini):
    db = DatabaseService(test_settings.sqlite_db_path)
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=fake_gemini)
    sid = "e2e-skip-qc-db"

    s1 = wf.start(
        session_id=sid,
        resume_text_input=SAMPLE_RESUME_TEXT,
        job_description_text=SAMPLE_JD_TEXT,
        execution_mode="parallel",
    )
    assert "__interrupt__" not in s1
    db.save_workflow_state(sid, s1)

    s2 = wf.resume(session_id=sid, payload={"action": "skip_qc"})
    assert "__interrupt__" not in s2
    assert s2["pending_interrupt"]["interrupt_type"] == "human_review"
    assert s2["qc_skipped"] is True
    assert s2["ats_report"] is None
    db.save_workflow_state(sid, s2)

    s3 = wf.resume(session_id=sid, payload={"action": "approve"})
    assert s3["is_interrupted"] is False
    assert s3["is_approved"] is True
    assert s3["ats_report"] is not None
    assert s3["exports_ready"] is True
    db.save_workflow_state(sid, s3)
