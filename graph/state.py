"""Centralized LangGraph workflow state definition.

Data isolation rule:
- `current_resume` and `approved_resume` contain ONLY pure resume content (`TailoredResume` dict).
- `user_feedback` and `pending_instructions` contain ONLY user comments/directives.
- `tailoring_metadata`, `qc_report`, `approval_record`, and `execution_log` are stored separately.
"""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional, TypedDict

from models.schemas import AgentStatus


def _merge_status_dicts(left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(left or {})
    merged.update(right or {})
    return merged


def _append_list(left: List[Any], right: List[Any]) -> List[Any]:
    return list(left or []) + list(right or [])


def _merge_error_message(left: Optional[str], right: Optional[str]) -> Optional[str]:
    # Allow explicit reset via None when starting/completing a sequential step
    if right is None:
        return None
    if left and right and left != right:
        return f"{left} | {right}"
    return right or left


def default_agent_statuses() -> Dict[str, Dict[str, Any]]:
    """Initial execution status tracker for all pipeline steps."""
    steps = [
        ("document_processing", "Document Processing"),
        ("agent_1_resume_analyzer", "Agent 1 — Resume Analyzer"),
        ("agent_2_job_analyzer", "Agent 2 — Job Description Analyzer"),
        ("agent_3_resume_tailor", "Agent 3 — Resume Tailoring Agent"),
        ("initial_review", "Initial Resume Review"),
        ("agent_4_quality_checker", "Agent 4 — Quality Checker (Optional)"),
        ("human_review", "Human-in-the-Loop Final Review"),
        ("revision", "Revision Loop (Agent 3)"),
        ("approval", "Freeze Approved Resume"),
        ("agent_5_ats_evaluator", "Agent 5 — Advanced ATS Evaluator"),
        ("document_generation", "DOCX & PDF Generation"),
    ]
    return {
        key: {
            "agent_id": key,
            "display_name": label,
            "status": AgentStatus.PENDING.value,
            "started_at": None,
            "completed_at": None,
            "duration_seconds": None,
            "message": "",
            "error": None,
        }
        for key, label in steps
    }


class WorkflowState(TypedDict, total=False):
    # Identity & config
    session_id: str
    max_revisions: int
    analysis_execution_mode: str  # "sequential" | "parallel"
    fallback_used: bool

    # Raw inputs (JSON-safe metadata; raw bytes passed during initial run via runner/service)
    resume_filename: str
    resume_text_input: str
    job_description_input: str

    # Document processing output
    parsed_document: Optional[Dict[str, Any]]
    normalized_jd_text: str

    # Agent 1 & Agent 2 outputs
    resume_analysis: Optional[Dict[str, Any]]
    jd_analysis: Optional[Dict[str, Any]]

    # Structure A: Pure Resume Content (NEVER mixed with user comments)
    current_resume: Optional[Dict[str, Any]]
    approved_resume: Optional[Dict[str, Any]]
    draft_versions: List[Dict[str, Any]]
    current_version_number: int

    # Internal Agent 3 change metadata (separate from resume)
    tailoring_metadata: Optional[Dict[str, Any]]

    # Structure B: Independent User Comments & Editing Instructions
    user_feedback: List[Dict[str, Any]]
    pending_instructions: List[Dict[str, Any]]
    accepted_qc_fixes: List[str]

    # Routing controls
    next_action: str  # "revise_initial" | "run_qc" | "skip_qc" | "revise_final" | "approve"
    run_qc: bool
    include_gemini_ats: bool
    include_external_ats: bool
    revision_count: int
    revision_limit_reached: bool
    revision_origin: str  # "initial_review" | "qc_review" | "human_review"

    # Agent 4: Optional QC output
    qc_report: Optional[Dict[str, Any]]
    qc_skipped: bool

    # Human Approval freeze metadata
    is_approved: bool
    approval_record: Optional[Dict[str, Any]]
    reviewer_note: str

    # Agent 5: Post-approval ATS report
    ats_report: Optional[Dict[str, Any]]

    # Generated export metadata (files contain ONLY approved_resume)
    exports_ready: bool
    generated_files: Dict[str, Any]

    # Status tracking & error handling (parallel-safe reducers)
    agent_statuses: Annotated[Dict[str, Dict[str, Any]], _merge_status_dicts]
    execution_log: Annotated[List[Dict[str, Any]], _append_list]
    current_stage: str
    is_interrupted: bool
    pending_interrupt: Optional[Dict[str, Any]]
    error_message: Annotated[Optional[str], _merge_error_message]
    has_failure: bool
