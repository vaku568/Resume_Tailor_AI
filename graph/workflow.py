"""LangGraph multi-agent orchestration for Resume Tailor Agentic AI System v2.1.

Graph topology:
  document_processing
    ├──(error)──> END
    ├──> resume_analyzer (Agent 1) ─┐
    └──> jd_analyzer     (Agent 2) ─┴──> resume_tailoring (Agent 3)
                                            ├──(error)──> END
                                            └──> initial_review [INTERRUPT]
                                                    ├──(revise_initial)──> revision ──> initial_review
                                                    ├──(run_qc)──────────> gemini_qc (Agent 4) ──> human_review [INTERRUPT]
                                                    └──(skip_qc)─────────> human_review [INTERRUPT]
                                                                              ├──(revise_final, < limit)──> revision ──> human_review
                                                                              ├──(run_qc)─────────────────> gemini_qc ──> human_review
                                                                              └──(approve)────────────────> approval (FREEZE)
                                                                                                              └──> ats_evaluation (Agent 5)
                                                                                                                      └──> document_generation
                                                                                                                              └──> END
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from agents.ats_evaluator import ATSEvaluatorAgent, ApprovalRequiredError
from agents.job_analyzer import JobDescriptionAnalyzerAgent
from agents.quality_checker import QualityCheckerAgent
from agents.resume_analyzer import ResumeAnalyzerAgent
from agents.resume_tailor import ResumeTailoringAgent
from config import AppSettings, load_settings
from graph.state import WorkflowState, default_agent_statuses
from models.schemas import (
    AgentStatus,
    ApprovalRecord,
    DraftVersion,
    JobDescriptionAnalysis,
    ParsedDocument,
    QCReport,
    ResumeAnalysis,
    TailoredResume,
    UserFeedbackItem,
    utc_now_iso,
)
from services.database import compute_resume_sha256
from services.document_generator import generate_docx_bytes, generate_pdf_bytes
from services.document_parser import DocumentValidationError, detect_sections, normalize_text, validate_job_description
from services.gemini_service import (
    GeminiService,
    get_gemini_service,
    is_connection_or_capacity_error,
)
from services.logger import get_logger, redact_secrets

logger = get_logger(__name__)


def extract_interrupt_info(raw_result: Dict[str, Any]) -> tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Separate LangGraph's raw `__interrupt__` objects from JSON-serializable workflow state.

    Never converts Interrupt objects with str() and never leaves `__interrupt__` inside
    the returned state dict. Extracts only structured review metadata from Interrupt.value.
    """
    clean_state = dict(raw_result or {})
    raw_interrupts = clean_state.pop("__interrupt__", None)

    interrupt_info: Optional[Dict[str, Any]] = None
    if raw_interrupts:
        items = list(raw_interrupts) if isinstance(raw_interrupts, (list, tuple)) else [raw_interrupts]
        first = items[0] if items else None
        if first is not None:
            raw_value = getattr(first, "value", None)
            interrupt_id = getattr(first, "id", None)
            extracted: Dict[str, Any] = {}
            if isinstance(raw_value, dict):
                # Copy only known JSON-safe review metadata fields
                for key in (
                    "interrupt_type",
                    "message",
                    "current_version_number",
                    "revision_count",
                    "max_revisions",
                    "revision_limit_reached",
                ):
                    if key in raw_value:
                        extracted[key] = raw_value[key]
            elif raw_value is not None:
                extracted["message"] = raw_value if isinstance(raw_value, (str, int, float, bool)) else None

            if interrupt_id is not None and isinstance(interrupt_id, str):
                extracted["interrupt_id"] = interrupt_id

            interrupt_info = extracted or {"interrupt_type": "human_review", "message": "Awaiting human review."}

    clean_state["is_interrupted"] = interrupt_info is not None
    clean_state["pending_interrupt"] = interrupt_info
    return clean_state, interrupt_info


def _status_entry(
    agent_id: str,
    display_name: str,
    status: AgentStatus,
    *,
    started_at: Optional[str] = None,
    duration_seconds: Optional[float] = None,
    message: str = "",
    error: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    return {
        agent_id: {
            "agent_id": agent_id,
            "display_name": display_name,
            "status": status.value,
            "started_at": started_at or utc_now_iso(),
            "completed_at": utc_now_iso() if status in (AgentStatus.COMPLETED, AgentStatus.FAILED, AgentStatus.SKIPPED) else None,
            "duration_seconds": round(duration_seconds, 2) if duration_seconds is not None else None,
            "message": message,
            "error": redact_secrets(error) if error else None,
        }
    }


def _log_item(step: str, status: str, message: str) -> List[Dict[str, Any]]:
    return [
        {
            "step": step,
            "status": status,
            "message": redact_secrets(message),
            "timestamp": utc_now_iso(),
        }
    ]


class ResumeTailorWorkflow:
    """Encapsulates the compiled LangGraph workflow and all 5 AI agents."""

    def __init__(
        self,
        *,
        settings: Optional[AppSettings] = None,
        gemini_service: Optional[GeminiService] = None,
        checkpointer: Optional[Any] = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.gemini = gemini_service or get_gemini_service(self.settings)

        self.agent1 = ResumeAnalyzerAgent(self.gemini)
        self.agent2 = JobDescriptionAnalyzerAgent(self.gemini)
        self.agent3 = ResumeTailoringAgent(self.gemini)
        self.agent4 = QualityCheckerAgent(self.gemini)
        self.agent5 = ATSEvaluatorAgent(settings=self.settings, gemini_service=self.gemini)

        self.checkpointer = checkpointer or MemorySaver()
        # In-memory cache for generated binary artifacts keyed by approved_version_id
        self.artifact_cache: Dict[str, Dict[str, bytes]] = {}
        self.default_execution_mode = (
            self.settings.analysis_execution_mode
            if self.settings.analysis_execution_mode in ("sequential", "parallel")
            else "sequential"
        )
        self.graph = self._build_graph(mode="parallel")
        self.sequential_graph = self._build_graph(mode="sequential")

    # ------------------------------------------------------------------
    # Graph Nodes
    # ------------------------------------------------------------------

    def _node_document_processing(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        try:
            parsed = state.get("parsed_document")
            if not parsed:
                raw_text = normalize_text(state.get("resume_text_input", ""))
                if len(raw_text) < 40:
                    raise DocumentValidationError(
                        "Insufficient resume text provided (minimum 40 characters)."
                    )
                parsed_doc = ParsedDocument(
                    filename=state.get("resume_filename") or "resume.txt",
                    file_type="txt",
                    file_size_bytes=len(raw_text.encode("utf-8")),
                    raw_text=raw_text,
                    page_count=1,
                    word_count=len(raw_text.split()),
                    detected_sections=detect_sections(raw_text),
                )
                parsed = parsed_doc.model_dump()

            normalized_jd = validate_job_description(state.get("job_description_input", ""))
            duration = time.monotonic() - t0
            return {
                "parsed_document": parsed,
                "normalized_jd_text": normalized_jd,
                "has_failure": False,
                "error_message": None,
                "current_stage": "analysis",
                "agent_statuses": _status_entry(
                    "document_processing",
                    "Document Processing",
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=duration,
                    message=f"Processed '{parsed['filename']}' ({parsed['word_count']} words).",
                ),
                "execution_log": _log_item(
                    "document_processing",
                    AgentStatus.COMPLETED.value,
                    f"Validated resume ({parsed['word_count']} words) and job description.",
                ),
            }
        except Exception as exc:
            msg = str(exc)
            return {
                "has_failure": True,
                "error_message": msg,
                "current_stage": "failed",
                "agent_statuses": _status_entry(
                    "document_processing",
                    "Document Processing",
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item("document_processing", AgentStatus.FAILED.value, msg),
            }

    def _node_resume_analyzer(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        try:
            parsed = state.get("parsed_document") or {}
            raw_text = parsed.get("raw_text", "")
            analysis = self.agent1.run(raw_text)
            return {
                "resume_analysis": analysis.model_dump(),
                "agent_statuses": _status_entry(
                    self.agent1.agent_id,
                    self.agent1.display_name,
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message=(
                        f"Extracted {len(analysis.technical_skills)} technical skills, "
                        f"{len(analysis.experience)} role(s), {len(analysis.projects)} project(s)."
                    ),
                ),
                "execution_log": _log_item(
                    self.agent1.agent_id,
                    AgentStatus.COMPLETED.value,
                    "Resume analysis completed successfully.",
                ),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            return {
                "error_message": f"Agent 1 failed: {msg}",
                "agent_statuses": _status_entry(
                    self.agent1.agent_id,
                    self.agent1.display_name,
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item(self.agent1.agent_id, AgentStatus.FAILED.value, msg),
            }

    def _node_jd_analyzer(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        try:
            jd_text = state.get("normalized_jd_text") or state.get("job_description_input", "")
            analysis = self.agent2.run(jd_text)
            return {
                "jd_analysis": analysis.model_dump(),
                "agent_statuses": _status_entry(
                    self.agent2.agent_id,
                    self.agent2.display_name,
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message=(
                        f"Identified '{analysis.job_title or 'Target Role'}' with "
                        f"{len(analysis.mandatory_skills)} mandatory skill(s) and "
                        f"{len(analysis.ats_keywords)} ATS keyword(s)."
                    ),
                ),
                "execution_log": _log_item(
                    self.agent2.agent_id,
                    AgentStatus.COMPLETED.value,
                    "Job description analysis completed successfully.",
                ),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            return {
                "error_message": f"Agent 2 failed: {msg}",
                "agent_statuses": _status_entry(
                    self.agent2.agent_id,
                    self.agent2.display_name,
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item(self.agent2.agent_id, AgentStatus.FAILED.value, msg),
            }

    def _node_resume_tailoring(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        # Guard against running Agent 3 if either upstream analyzer failed
        statuses = state.get("agent_statuses") or {}
        a1_failed = (statuses.get(self.agent1.agent_id) or {}).get("status") == AgentStatus.FAILED.value
        a2_failed = (statuses.get(self.agent2.agent_id) or {}).get("status") == AgentStatus.FAILED.value
        if state.get("has_failure") or a1_failed or a2_failed or not state.get("resume_analysis") or not state.get("jd_analysis"):
            msg = state.get("error_message") or "Upstream analysis missing; cannot tailor resume."
            return {
                "has_failure": True,
                "error_message": msg,
                "current_stage": "failed",
                "agent_statuses": _status_entry(
                    self.agent3.agent_id,
                    self.agent3.display_name,
                    AgentStatus.SKIPPED,
                    started_at=started,
                    duration_seconds=0.0,
                    message="Skipped because Agent 1 or Agent 2 did not complete.",
                ),
            }

        try:
            resume_analysis = ResumeAnalysis.model_validate(state["resume_analysis"])
            jd_analysis = JobDescriptionAnalysis.model_validate(state["jd_analysis"])
            raw_text = (state.get("parsed_document") or {}).get("raw_text", "")

            response = self.agent3.tailor_initial(
                resume_analysis=resume_analysis,
                jd_analysis=jd_analysis,
                raw_resume_text=raw_text,
            )

            version_num = 1
            draft = DraftVersion(
                version_number=version_num,
                version_label="v1 — Initial AI Tailored Draft",
                source="agent3_initial",
                resume_content=response.tailored_resume,
                change_notes=list(response.change_metadata.summary_of_changes),
            )
            versions = list(state.get("draft_versions") or []) + [draft.model_dump()]

            return {
                "current_resume": response.tailored_resume.model_dump(),
                "tailoring_metadata": response.change_metadata.model_dump(),
                "draft_versions": versions,
                "current_version_number": version_num,
                "current_stage": "initial_review",
                "has_failure": False,
                "error_message": None,
                "agent_statuses": _status_entry(
                    self.agent3.agent_id,
                    self.agent3.display_name,
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message="Generated initial tailored resume draft (v1).",
                ),
                "execution_log": _log_item(
                    self.agent3.agent_id,
                    AgentStatus.COMPLETED.value,
                    "Initial tailored resume generated without fabrication.",
                ),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            return {
                "has_failure": True,
                "error_message": f"Agent 3 failed: {msg}",
                "current_stage": "failed",
                "agent_statuses": _status_entry(
                    self.agent3.agent_id,
                    self.agent3.display_name,
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item(self.agent3.agent_id, AgentStatus.FAILED.value, msg),
            }

    def _node_initial_review(self, state: WorkflowState) -> Dict[str, Any]:
        """Human-in-the-loop pause for initial resume editing, comments, and QC choice."""
        decision = interrupt(
            {
                "interrupt_type": "initial_review",
                "message": "Review and optionally edit the initial tailored resume. Choose to send edits to Agent 3, run Gemini QC, or skip QC.",
                "current_version_number": state.get("current_version_number", 1),
            }
        )
        decision = decision or {}
        action = decision.get("action", "skip_qc")

        versions = list(state.get("draft_versions") or [])
        current_resume = state.get("current_resume")
        version_num = int(state.get("current_version_number", 1))

        # Apply manual section edits directly to Structure A (never comments!)
        if decision.get("updated_resume"):
            validated = TailoredResume.model_validate(decision["updated_resume"])
            current_resume = validated.model_dump()
            version_num += 1
            versions.append(
                DraftVersion(
                    version_number=version_num,
                    version_label=f"v{version_num} — Manual Edit",
                    source="manual_edit",
                    resume_content=validated,
                    change_notes=["User saved manual edits to resume content."],
                ).model_dump()
            )

        # Keep user comments/instructions strictly in Structure B
        feedback_list = list(state.get("user_feedback") or [])
        pending_instructions: List[Dict[str, Any]] = []
        for raw_inst in decision.get("instructions") or []:
            text = (raw_inst.get("instruction") or "").strip() if isinstance(raw_inst, dict) else str(raw_inst).strip()
            if not text:
                continue
            item = UserFeedbackItem(
                id=f"fb_{uuid.uuid4().hex[:8]}",
                stage="initial_review",
                target_section=raw_inst.get("target_section", "General") if isinstance(raw_inst, dict) else "General",
                instruction=text,
                sent_to_agent3=(action == "revise_initial"),
            ).model_dump()
            feedback_list.append(item)
            pending_instructions.append(item)

        updates: Dict[str, Any] = {
            "current_resume": current_resume,
            "draft_versions": versions,
            "current_version_number": version_num,
            "user_feedback": feedback_list,
            "pending_instructions": pending_instructions,
            "next_action": action,
            "run_qc": action == "run_qc",
            "revision_origin": "initial_review",
            "agent_statuses": _status_entry(
                "initial_review",
                "Initial Resume Review",
                AgentStatus.COMPLETED,
                message=f"Initial review completed (action: {action}).",
            ),
            "execution_log": _log_item(
                "initial_review",
                AgentStatus.COMPLETED.value,
                f"User selected '{action}' ({len(pending_instructions)} instruction(s)).",
            ),
        }

        if action == "skip_qc":
            updates["qc_skipped"] = True
            updates["agent_statuses"].update(
                _status_entry(
                    self.agent4.agent_id,
                    self.agent4.display_name,
                    AgentStatus.SKIPPED,
                    message="Skipped by user — proceeding directly to human final review.",
                )
            )
            updates["current_stage"] = "human_review"
        elif action == "run_qc":
            updates["qc_skipped"] = False
            updates["current_stage"] = "gemini_qc"
        else:
            updates["current_stage"] = "revision"

        return updates

    def _node_gemini_qc(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        try:
            current = TailoredResume.model_validate(state["current_resume"])
            jd_analysis = (
                JobDescriptionAnalysis.model_validate(state["jd_analysis"])
                if state.get("jd_analysis")
                else None
            )
            raw_text = (state.get("parsed_document") or {}).get("raw_text", "")
            report = self.agent4.run(
                tailored_resume=current,
                raw_resume_text=raw_text,
                jd_analysis=jd_analysis,
            )
            return {
                "qc_report": report.model_dump(),
                "qc_skipped": False,
                "current_stage": "human_review",
                "has_failure": False,
                "error_message": None,
                "agent_statuses": _status_entry(
                    self.agent4.agent_id,
                    self.agent4.display_name,
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message=f"QC score: {report.qc_score}/100 ({len(report.issues)} issue(s) flagged).",
                ),
                "execution_log": _log_item(
                    self.agent4.agent_id,
                    AgentStatus.COMPLETED.value,
                    f"Optional Gemini QC finished with score {report.qc_score}/100.",
                ),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            # QC is optional, so report failure clearly without permanently blocking human review
            return {
                "qc_report": None,
                "error_message": f"Optional Agent 4 QC failed (you may still proceed to human review): {msg}",
                "current_stage": "human_review",
                "agent_statuses": _status_entry(
                    self.agent4.agent_id,
                    self.agent4.display_name,
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                    message="QC failed; continuing to human review since QC is optional.",
                ),
                "execution_log": _log_item(
                    self.agent4.agent_id,
                    AgentStatus.FAILED.value,
                    f"Optional QC failed: {msg}",
                ),
            }

    def _node_human_review(self, state: WorkflowState) -> Dict[str, Any]:
        """Human-in-the-loop final review gate before freezing and ATS evaluation."""
        max_revs = int(state.get("max_revisions", self.settings.max_revisions))
        rev_count = int(state.get("revision_count", 0))
        decision = interrupt(
            {
                "interrupt_type": "human_review",
                "message": "Perform final human review. Approve to freeze the resume for ATS evaluation, or request a revision.",
                "current_version_number": state.get("current_version_number", 1),
                "revision_count": rev_count,
                "max_revisions": max_revs,
                "revision_limit_reached": rev_count >= max_revs,
            }
        )
        decision = decision or {}
        action = decision.get("action", "approve")

        versions = list(state.get("draft_versions") or [])
        current_resume = state.get("current_resume")
        version_num = int(state.get("current_version_number", 1))

        if decision.get("updated_resume"):
            validated = TailoredResume.model_validate(decision["updated_resume"])
            current_resume = validated.model_dump()
            version_num += 1
            versions.append(
                DraftVersion(
                    version_number=version_num,
                    version_label=f"v{version_num} — Final Review Manual Edit",
                    source="manual_edit",
                    resume_content=validated,
                    change_notes=["User edited resume content during final review."],
                ).model_dump()
            )

        # Update QC issue decisions if submitted
        qc_report_dict = state.get("qc_report")
        accepted_fixes: List[str] = []
        qc_decisions: Dict[str, str] = decision.get("qc_decisions") or {}
        if qc_report_dict and qc_decisions:
            qc_report = QCReport.model_validate(qc_report_dict)
            for issue in qc_report.issues:
                if issue.id in qc_decisions:
                    choice = qc_decisions[issue.id]
                    if choice in ("pending", "accepted", "rejected"):
                        issue.decision = choice  # type: ignore[assignment]
                if issue.decision == "accepted":
                    accepted_fixes.append(f"[{issue.section}] {issue.suggested_fix}")
            qc_report_dict = qc_report.model_dump()
        elif decision.get("accepted_qc_fixes"):
            accepted_fixes = list(decision["accepted_qc_fixes"])

        # Store comments/instructions separately
        feedback_list = list(state.get("user_feedback") or [])
        pending_instructions: List[Dict[str, Any]] = []
        for raw_inst in decision.get("instructions") or []:
            text = (raw_inst.get("instruction") or "").strip() if isinstance(raw_inst, dict) else str(raw_inst).strip()
            if not text:
                continue
            item = UserFeedbackItem(
                id=f"fb_{uuid.uuid4().hex[:8]}",
                stage="final_review",
                target_section=raw_inst.get("target_section", "General") if isinstance(raw_inst, dict) else "General",
                instruction=text,
                sent_to_agent3=(action == "revise_final"),
            ).model_dump()
            feedback_list.append(item)
            pending_instructions.append(item)

        # Enforce revision limit
        limit_reached = rev_count >= max_revs
        if action == "revise_final" and limit_reached:
            action = "limit_blocked"

        updates: Dict[str, Any] = {
            "current_resume": current_resume,
            "draft_versions": versions,
            "current_version_number": version_num,
            "user_feedback": feedback_list,
            "pending_instructions": pending_instructions,
            "accepted_qc_fixes": accepted_fixes,
            "qc_report": qc_report_dict,
            "next_action": action,
            "revision_origin": "human_review",
            "revision_limit_reached": limit_reached,
            "reviewer_note": str(decision.get("reviewer_note", "")).strip(),
            "include_gemini_ats": bool(decision.get("include_gemini_ats", state.get("include_gemini_ats", False))),
            "include_external_ats": bool(decision.get("include_external_ats", state.get("include_external_ats", True))),
        }

        if action == "approve":
            updates["agent_statuses"] = _status_entry(
                "human_review",
                "Human-in-the-Loop Final Review",
                AgentStatus.COMPLETED,
                message="Approved by human reviewer.",
            )
            updates["current_stage"] = "approval"
            updates["execution_log"] = _log_item("human_review", AgentStatus.COMPLETED.value, "Human reviewer approved the resume.")
        elif action == "run_qc":
            updates["current_stage"] = "gemini_qc"
            updates["execution_log"] = _log_item("human_review", AgentStatus.RUNNING.value, "User requested optional Gemini QC.")
        elif action == "limit_blocked":
            updates["error_message"] = (
                f"Maximum revision limit ({max_revs}) reached. You can still edit manually or approve the resume."
            )
            updates["agent_statuses"] = _status_entry(
                "human_review",
                "Human-in-the-Loop Final Review",
                AgentStatus.RUNNING,
                message=f"Revision limit ({max_revs}) reached.",
            )
            updates["execution_log"] = _log_item("human_review", "Limit Reached", updates["error_message"])
        else:
            updates["current_stage"] = "revision"
            updates["execution_log"] = _log_item(
                "human_review",
                AgentStatus.RUNNING.value,
                f"Revision requested ({len(pending_instructions)} instruction(s), {len(accepted_fixes)} QC fix(es)).",
            )
        return updates

    def _node_revision(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        rev_count = int(state.get("revision_count", 0))
        max_revs = int(state.get("max_revisions", self.settings.max_revisions))

        if rev_count >= max_revs:
            msg = f"Revision limit ({max_revs}) reached."
            return {
                "revision_limit_reached": True,
                "error_message": msg,
                "agent_statuses": _status_entry(
                    "revision",
                    "Revision Loop (Agent 3)",
                    AgentStatus.SKIPPED,
                    started_at=started,
                    duration_seconds=0.0,
                    message=msg,
                ),
                "execution_log": _log_item("revision", AgentStatus.SKIPPED.value, msg),
            }

        try:
            current = TailoredResume.model_validate(state["current_resume"])
            resume_analysis = ResumeAnalysis.model_validate(state["resume_analysis"])
            jd_analysis = JobDescriptionAnalysis.model_validate(state["jd_analysis"])
            raw_text = (state.get("parsed_document") or {}).get("raw_text", "")
            instructions = [
                UserFeedbackItem.model_validate(i) for i in (state.get("pending_instructions") or [])
            ]
            accepted_qc_fixes = list(state.get("accepted_qc_fixes") or [])

            response = self.agent3.revise(
                current_resume=current,
                resume_analysis=resume_analysis,
                jd_analysis=jd_analysis,
                raw_resume_text=raw_text,
                instructions=instructions,
                accepted_qc_fixes=accepted_qc_fixes,
            )

            new_rev_count = rev_count + 1
            new_ver = int(state.get("current_version_number", 1)) + 1
            source = "agent3_qc_revision" if accepted_qc_fixes else "agent3_revision"
            label = (
                f"v{new_ver} — AI Revision #{new_rev_count} (QC fixes applied)"
                if accepted_qc_fixes
                else f"v{new_ver} — AI Revision #{new_rev_count}"
            )
            versions = list(state.get("draft_versions") or [])
            versions.append(
                DraftVersion(
                    version_number=new_ver,
                    version_label=label,
                    source=source,  # type: ignore[arg-type]
                    resume_content=response.tailored_resume,
                    change_notes=list(response.change_metadata.summary_of_changes),
                ).model_dump()
            )
            return {
                "current_resume": response.tailored_resume.model_dump(),
                "tailoring_metadata": response.change_metadata.model_dump(),
                "draft_versions": versions,
                "current_version_number": new_ver,
                "revision_count": new_rev_count,
                "revision_limit_reached": new_rev_count >= max_revs,
                "pending_instructions": [],
                "accepted_qc_fixes": [],
                "has_failure": False,
                "error_message": None,
                "current_stage": state.get("revision_origin", "human_review"),
                "agent_statuses": _status_entry(
                    "revision",
                    "Revision Loop (Agent 3)",
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message=f"Generated {label} ({new_rev_count}/{max_revs} revisions used).",
                ),
                "execution_log": _log_item("revision", AgentStatus.COMPLETED.value, f"Created {label}."),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            return {
                "error_message": f"Revision failed: {msg}",
                "agent_statuses": _status_entry(
                    "revision",
                    "Revision Loop (Agent 3)",
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item("revision", AgentStatus.FAILED.value, msg),
            }

    def _node_approval(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        approved_resume = TailoredResume.model_validate(state["current_resume"])
        approved_version_id = f"APR-{uuid.uuid4().hex[:8].upper()}"
        version_num = int(state.get("current_version_number", 1)) + 1
        digest = compute_resume_sha256(approved_resume)

        record = ApprovalRecord(
            approved_version_id=approved_version_id,
            version_number=version_num,
            approved_at=utc_now_iso(),
            approved_by="Human Reviewer",
            content_sha256=digest,
            is_frozen=True,
            reviewer_note=state.get("reviewer_note", ""),
        )
        frozen_draft = DraftVersion(
            version_number=version_num,
            version_label=f"v{version_num} — APPROVED & FROZEN ({approved_version_id})",
            source="approved_frozen",
            resume_content=approved_resume,
            change_notes=[f"Frozen at {record.approved_at} (SHA-256: {digest[:12]}...)."],
            is_frozen=True,
            approved_version_id=approved_version_id,
        )
        versions = list(state.get("draft_versions") or []) + [frozen_draft.model_dump()]
        return {
            "is_approved": True,
            "approved_resume": approved_resume.model_dump(),
            "current_resume": approved_resume.model_dump(),
            "approval_record": record.model_dump(),
            "draft_versions": versions,
            "current_version_number": version_num,
            "current_stage": "ats_evaluation",
            "has_failure": False,
            "error_message": None,
            "agent_statuses": _status_entry(
                "approval",
                "Freeze Approved Resume",
                AgentStatus.COMPLETED,
                started_at=started,
                duration_seconds=0.01,
                message=f"Frozen under ID {approved_version_id}.",
            ),
            "execution_log": _log_item(
                "approval",
                AgentStatus.COMPLETED.value,
                f"Resume approved and frozen (version ID: {approved_version_id}).",
            ),
        }

    def _node_ats_evaluation(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        try:
            if not state.get("is_approved") or not state.get("approval_record"):
                raise ApprovalRequiredError("ATS evaluation requires an approved, frozen resume.")

            approved_resume = TailoredResume.model_validate(state["approved_resume"])
            approval_record = ApprovalRecord.model_validate(state["approval_record"])
            jd_analysis = JobDescriptionAnalysis.model_validate(state["jd_analysis"])

            # Generate PDF bytes strictly from approved_resume so external ATS adapters receive clean file
            pdf_bytes = generate_pdf_bytes(approved_resume)
            self.artifact_cache.setdefault(approval_record.approved_version_id, {})["pdf"] = pdf_bytes

            report = self.agent5.run(
                approved_resume=approved_resume,
                approval_record=approval_record,
                jd_analysis=jd_analysis,
                raw_jd_text=state.get("normalized_jd_text", ""),
                include_gemini_assessment=bool(state.get("include_gemini_ats", False)),
                include_external_ats=bool(state.get("include_external_ats", True)),
                document_bytes=pdf_bytes,
                document_filename=f"resume_{approval_record.approved_version_id}.pdf",
            )
            return {
                "ats_report": report.model_dump(),
                "current_stage": "document_generation",
                "agent_statuses": _status_entry(
                    self.agent5.agent_id,
                    self.agent5.display_name,
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message=f"Estimated custom ATS score: {report.custom_ats.overall_score:.1f}/100.",
                ),
                "execution_log": _log_item(
                    self.agent5.agent_id,
                    AgentStatus.COMPLETED.value,
                    f"ATS evaluation complete (estimated custom score: {report.custom_ats.overall_score:.1f}/100).",
                ),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            return {
                "has_failure": True,
                "error_message": f"Agent 5 ATS evaluation failed: {msg}",
                "agent_statuses": _status_entry(
                    self.agent5.agent_id,
                    self.agent5.display_name,
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item(self.agent5.agent_id, AgentStatus.FAILED.value, msg),
            }

    def _node_document_generation(self, state: WorkflowState) -> Dict[str, Any]:
        started = utc_now_iso()
        t0 = time.monotonic()
        try:
            if not state.get("is_approved") or not state.get("approved_resume"):
                raise ApprovalRequiredError("Final exports can only be generated after human approval.")

            approved_resume = TailoredResume.model_validate(state["approved_resume"])
            approval_id = (state.get("approval_record") or {}).get("approved_version_id", "APPROVED")

            docx_bytes = generate_docx_bytes(approved_resume)
            pdf_bytes = generate_pdf_bytes(approved_resume)
            self.artifact_cache[approval_id] = {"docx": docx_bytes, "pdf": pdf_bytes}

            safe_name = (approved_resume.candidate_info.full_name or "candidate").strip().replace(" ", "_")
            meta = {
                "approved_version_id": approval_id,
                "docx_filename": f"{safe_name}_Tailored_Resume_{approval_id}.docx",
                "pdf_filename": f"{safe_name}_Tailored_Resume_{approval_id}.pdf",
                "docx_size_bytes": len(docx_bytes),
                "pdf_size_bytes": len(pdf_bytes),
                "generated_at": utc_now_iso(),
            }
            return {
                "exports_ready": True,
                "generated_files": meta,
                "current_stage": "completed",
                "agent_statuses": _status_entry(
                    "document_generation",
                    "DOCX & PDF Generation",
                    AgentStatus.COMPLETED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    message=f"Generated ATS-friendly DOCX ({len(docx_bytes):,} B) and PDF ({len(pdf_bytes):,} B).",
                ),
                "execution_log": _log_item(
                    "document_generation",
                    AgentStatus.COMPLETED.value,
                    "Final DOCX and PDF generated from pure approved resume content.",
                ),
            }
        except Exception as exc:
            msg = redact_secrets(str(exc))
            return {
                "has_failure": True,
                "error_message": f"Document generation failed: {msg}",
                "agent_statuses": _status_entry(
                    "document_generation",
                    "DOCX & PDF Generation",
                    AgentStatus.FAILED,
                    started_at=started,
                    duration_seconds=time.monotonic() - t0,
                    error=msg,
                ),
                "execution_log": _log_item("document_generation", AgentStatus.FAILED.value, msg),
            }

    # ------------------------------------------------------------------
    # Conditional Routers
    # ------------------------------------------------------------------

    @staticmethod
    def _route_after_processing(state: WorkflowState) -> List[str] | str:
        if state.get("has_failure"):
            return END
        return ["resume_analyzer", "jd_analyzer"]

    @staticmethod
    def _route_after_processing_sequential(state: WorkflowState) -> str:
        if state.get("has_failure"):
            return END
        return "resume_analyzer"

    @staticmethod
    def _route_after_tailoring(state: WorkflowState) -> str:
        if state.get("has_failure") or not state.get("current_resume"):
            return END
        return "initial_review"

    @staticmethod
    def _route_after_initial_review(state: WorkflowState) -> str:
        action = state.get("next_action", "skip_qc")
        if action == "revise_initial":
            return "revision"
        if action == "run_qc":
            return "gemini_qc"
        return "human_review"

    @staticmethod
    def _route_after_human_review(state: WorkflowState) -> str:
        action = state.get("next_action", "approve")
        if action == "approve":
            return "approval"
        if action == "run_qc":
            return "gemini_qc"
        if action == "revise_final":
            return "revision"
        # limit_blocked returns to human review pause
        return "human_review"

    @staticmethod
    def _route_after_revision(state: WorkflowState) -> str:
        origin = state.get("revision_origin", "human_review")
        if origin == "initial_review":
            return "initial_review"
        return "human_review"

    @staticmethod
    def _route_after_ats(state: WorkflowState) -> str:
        if state.get("has_failure"):
            return END
        return "document_generation"

    # ------------------------------------------------------------------
    # Graph Compilation & Public Invocation Helpers
    # ------------------------------------------------------------------

    def _build_graph(self, mode: str = "parallel"):
        builder = StateGraph(WorkflowState)

        builder.add_node("document_processing", self._node_document_processing)
        builder.add_node("resume_analyzer", self._node_resume_analyzer)
        builder.add_node("jd_analyzer", self._node_jd_analyzer)
        builder.add_node("resume_tailoring", self._node_resume_tailoring)
        builder.add_node("initial_review", self._node_initial_review)
        builder.add_node("gemini_qc", self._node_gemini_qc)
        builder.add_node("human_review", self._node_human_review)
        builder.add_node("revision", self._node_revision)
        builder.add_node("approval", self._node_approval)
        builder.add_node("ats_evaluation", self._node_ats_evaluation)
        builder.add_node("document_generation", self._node_document_generation)

        builder.add_edge(START, "document_processing")
        if mode == "sequential":
            builder.add_conditional_edges(
                "document_processing",
                self._route_after_processing_sequential,
                ["resume_analyzer", END],
            )
            builder.add_edge("resume_analyzer", "jd_analyzer")
            builder.add_edge("jd_analyzer", "resume_tailoring")
        else:
            builder.add_conditional_edges(
                "document_processing",
                self._route_after_processing,
                ["resume_analyzer", "jd_analyzer", END],
            )
            builder.add_edge(["resume_analyzer", "jd_analyzer"], "resume_tailoring")

        builder.add_conditional_edges(
            "resume_tailoring",
            self._route_after_tailoring,
            ["initial_review", END],
        )
        builder.add_conditional_edges(
            "initial_review",
            self._route_after_initial_review,
            ["revision", "gemini_qc", "human_review"],
        )
        builder.add_edge("gemini_qc", "human_review")
        builder.add_conditional_edges(
            "human_review",
            self._route_after_human_review,
            ["approval", "gemini_qc", "revision", "human_review"],
        )
        builder.add_conditional_edges(
            "revision",
            self._route_after_revision,
            ["initial_review", "human_review"],
        )
        builder.add_edge("approval", "ats_evaluation")
        builder.add_conditional_edges(
            "ats_evaluation",
            self._route_after_ats,
            ["document_generation", END],
        )
        builder.add_edge("document_generation", END)

        return builder.compile(checkpointer=self.checkpointer)

    def _config(self, session_id: str) -> Dict[str, Any]:
        return {"configurable": {"thread_id": session_id}}

    def _active_graph(self, mode: Optional[str] = None):
        chosen = (mode or self.default_execution_mode).lower()
        return self.sequential_graph if chosen == "sequential" else self.graph

    @staticmethod
    def _merge_node_update(base_state: Dict[str, Any], update: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(base_state)
        for key, value in update.items():
            if key == "agent_statuses":
                statuses = dict(merged.get("agent_statuses") or {})
                statuses.update(value or {})
                merged["agent_statuses"] = statuses
            elif key == "execution_log":
                merged["execution_log"] = list(merged.get("execution_log") or []) + list(value or [])
            else:
                merged[key] = value
        return merged

    def start(
        self,
        *,
        session_id: str,
        parsed_document: Optional[ParsedDocument] = None,
        resume_text_input: str = "",
        job_description_text: str,
        max_revisions: Optional[int] = None,
        execution_mode: Optional[str] = None,
        auto_fallback: bool = True,
    ) -> Dict[str, Any]:
        """Start the workflow through Agent 1, Agent 2, and Agent 3 to initial_review interrupt.

        Supports configurable `execution_mode` ('sequential' or 'parallel').
        When `parallel` mode fails due to connection/capacity/rate-limit errors, automatically
        falls back to sequential retry for ONLY the failed agent(s), preserving completed outputs.
        """
        mode = (execution_mode or self.default_execution_mode).lower()
        if mode not in ("sequential", "parallel"):
            mode = "sequential"

        initial_state: WorkflowState = {
            "session_id": session_id,
            "max_revisions": max_revisions or self.settings.max_revisions,
            "analysis_execution_mode": mode,
            "fallback_used": False,
            "resume_filename": parsed_document.filename if parsed_document else "resume.txt",
            "resume_text_input": resume_text_input,
            "job_description_input": job_description_text,
            "parsed_document": parsed_document.model_dump() if parsed_document else None,
            "normalized_jd_text": "",
            "resume_analysis": None,
            "jd_analysis": None,
            "current_resume": None,
            "approved_resume": None,
            "draft_versions": [],
            "current_version_number": 0,
            "tailoring_metadata": None,
            "user_feedback": [],
            "pending_instructions": [],
            "accepted_qc_fixes": [],
            "next_action": "",
            "run_qc": False,
            "include_gemini_ats": False,
            "include_external_ats": True,
            "revision_count": 0,
            "revision_limit_reached": False,
            "revision_origin": "initial_review",
            "qc_report": None,
            "qc_skipped": False,
            "is_approved": False,
            "approval_record": None,
            "reviewer_note": "",
            "ats_report": None,
            "exports_ready": False,
            "generated_files": {},
            "agent_statuses": default_agent_statuses(),
            "execution_log": _log_item(
                "workflow",
                "Started",
                f"Starting analysis pipeline in {mode.upper()} mode.",
            ),
            "current_stage": "document_processing",
            "is_interrupted": False,
            "pending_interrupt": None,
            "error_message": None,
            "has_failure": False,
        }

        target_graph = self._active_graph(mode)
        raw_result = target_graph.invoke(initial_state, config=self._config(session_id))
        result, _ = extract_interrupt_info(raw_result)

        # Automatic sequential fallback when parallel mode fails due to transient connection/capacity issue
        if mode == "parallel" and auto_fallback and result.get("has_failure"):
            statuses = result.get("agent_statuses") or {}
            a1_err = (statuses.get(self.agent1.agent_id) or {}).get("error") or ""
            a2_err = (statuses.get(self.agent2.agent_id) or {}).get("error") or ""
            a1_failed = (statuses.get(self.agent1.agent_id) or {}).get("status") == AgentStatus.FAILED.value
            a2_failed = (statuses.get(self.agent2.agent_id) or {}).get("status") == AgentStatus.FAILED.value

            recoverable = (
                (a1_failed and is_connection_or_capacity_error(a1_err))
                or (a2_failed and is_connection_or_capacity_error(a2_err))
            )
            if recoverable:
                logger.warning(
                    "Parallel execution encountered connection/capacity failure; "
                    "falling back to sequential retry for failed agent(s) only."
                )
                fallback_state = dict(result)
                fallback_state["fallback_used"] = True
                fallback_state["analysis_execution_mode"] = "sequential"
                fallback_state["execution_log"] = list(result.get("execution_log") or []) + _log_item(
                    "workflow",
                    "Fallback",
                    "Parallel mode failed due to connection/capacity error; retrying failed agent(s) sequentially while preserving completed outputs.",
                )
                return self.retry_failed_agents(session_id=session_id, current_state=fallback_state)

        return result

    def retry_failed_agents(
        self,
        *,
        session_id: str,
        current_state: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Retry ONLY failed/missing Agent 1, Agent 2, or Agent 3 sequentially.

        Preserves every successfully completed agent output and resumes the LangGraph
        pipeline directly to the `initial_review` HITL pause once tailoring completes.
        """
        state = dict(current_state or self.get_current_values(session_id))
        if not state or not state.get("parsed_document"):
            raise DocumentValidationError("No parsed resume found to retry. Please re-upload your resume.")

        state["has_failure"] = False
        state["error_message"] = None
        errors: List[str] = []
        delta_statuses: Dict[str, Dict[str, Any]] = {}
        delta_logs: List[Dict[str, Any]] = []
        delta_payload: Dict[str, Any] = {
            "has_failure": False,
            "error_message": None,
            "analysis_execution_mode": "sequential",
            "fallback_used": bool(state.get("fallback_used", False)),
        }

        if state.get("fallback_used"):
            delta_logs.extend(
                _log_item(
                    "workflow",
                    "Fallback",
                    "Parallel mode failed due to connection/capacity error; retrying failed agent(s) sequentially while preserving completed outputs.",
                )
            )

        # 1. Retry Agent 1 only if not already completed
        if not state.get("resume_analysis"):
            a1_update = self._node_resume_analyzer(state)
            state = self._merge_node_update(state, a1_update)
            if a1_update.get("resume_analysis"):
                delta_payload["resume_analysis"] = a1_update["resume_analysis"]
            delta_statuses.update(a1_update.get("agent_statuses") or {})
            delta_logs.extend(a1_update.get("execution_log") or [])
            if a1_update.get("error_message"):
                errors.append(a1_update["error_message"])

        # 2. Retry Agent 2 only if not already completed
        if not state.get("jd_analysis"):
            a2_update = self._node_jd_analyzer(state)
            state = self._merge_node_update(state, a2_update)
            if a2_update.get("jd_analysis"):
                delta_payload["jd_analysis"] = a2_update["jd_analysis"]
            delta_statuses.update(a2_update.get("agent_statuses") or {})
            delta_logs.extend(a2_update.get("execution_log") or [])
            if a2_update.get("error_message"):
                errors.append(a2_update["error_message"])

        delta_payload["agent_statuses"] = delta_statuses
        delta_payload["execution_log"] = delta_logs

        if errors or not state.get("resume_analysis") or not state.get("jd_analysis"):
            err_msg = " | ".join(errors) if errors else "Upstream analysis incomplete."
            delta_payload["has_failure"] = True
            delta_payload["error_message"] = err_msg
            delta_payload["current_stage"] = "failed"
            state["has_failure"] = True
            state["error_message"] = err_msg
            state["current_stage"] = "failed"
            self.sequential_graph.update_state(self._config(session_id), delta_payload, as_node="jd_analyzer")
            return state

        # 3. Both analyses are now preserved/ready -> run Agent 3 through LangGraph so HITL interrupt registers cleanly
        cfg = self._config(session_id)
        self.sequential_graph.update_state(cfg, delta_payload, as_node="jd_analyzer")
        raw_result = self.sequential_graph.invoke(None, config=cfg)
        clean_result, _ = extract_interrupt_info(raw_result)
        return clean_result

    def resume(self, *, session_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Resume an interrupted LangGraph workflow (initial_review or human_review)."""
        raw_result = self.graph.invoke(Command(resume=payload), config=self._config(session_id))
        clean_result, _ = extract_interrupt_info(raw_result)
        return clean_result

    def get_state_snapshot(self, session_id: str) -> Any:
        return self.graph.get_state(self._config(session_id))

    def get_current_values(self, session_id: str) -> Dict[str, Any]:
        snapshot = self.get_state_snapshot(session_id)
        return dict(snapshot.values) if snapshot and snapshot.values else {}
