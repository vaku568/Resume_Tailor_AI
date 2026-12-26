"""Shared Streamlit UI helpers, state sync, HTML preview, and section editor."""

from __future__ import annotations

import html
import uuid
from typing import Any, Dict, List, Optional

import streamlit as st

from config import AppSettings, load_settings
from graph.state import default_agent_statuses
from graph.workflow import ResumeTailorWorkflow, extract_interrupt_info
from models.schemas import (
    AgentStatus,
    ApprovalRecord,
    CandidateInfo,
    CertificationItem,
    DraftVersion,
    EducationItem,
    ExperienceItem,
    FinalATSReport,
    ProjectItem,
    QCReport,
    TailoredResume,
    UserFeedbackItem,
)
from services.database import DatabaseService
from services.document_generator import generate_docx_bytes, generate_pdf_bytes


def get_settings() -> AppSettings:
    return load_settings(reload_env=True)


@st.cache_resource
def get_db_service() -> DatabaseService:
    settings = load_settings()
    return DatabaseService(settings.sqlite_db_path)


@st.cache_resource
def get_workflow_engine() -> ResumeTailorWorkflow:
    settings = load_settings()
    return ResumeTailorWorkflow(settings=settings)


def init_session_state() -> None:
    """Ensure Streamlit session_state has isolated keys for workflow, resume, and feedback."""
    if "session_id" not in st.session_state:
        st.session_state["session_id"] = f"rt-{uuid.uuid4().hex[:10]}"
    if "workflow_state" not in st.session_state:
        st.session_state["workflow_state"] = {
            "session_id": st.session_state["session_id"],
            "agent_statuses": default_agent_statuses(),
            "draft_versions": [],
            "user_feedback": [],
            "execution_log": [],
            "current_stage": "upload",
            "is_approved": False,
            "revision_count": 0,
            "max_revisions": load_settings().max_revisions,
        }
    if "active_page" not in st.session_state:
        st.session_state["active_page"] = "Dashboard"
    if "pending_initial_draft_comments" not in st.session_state:
        st.session_state["pending_initial_draft_comments"] = []
    if "pending_final_draft_comments" not in st.session_state:
        st.session_state["pending_final_draft_comments"] = []
    if "qc_issue_decisions" not in st.session_state:
        st.session_state["qc_issue_decisions"] = {}


def reset_workflow_session() -> None:
    """Start a brand-new clean session without deleting historical DB sessions."""
    st.session_state["session_id"] = f"rt-{uuid.uuid4().hex[:10]}"
    st.session_state["workflow_state"] = {
        "session_id": st.session_state["session_id"],
        "agent_statuses": default_agent_statuses(),
        "draft_versions": [],
        "user_feedback": [],
        "execution_log": [],
        "current_stage": "upload",
        "is_approved": False,
        "revision_count": 0,
        "max_revisions": load_settings().max_revisions,
    }
    st.session_state["pending_initial_draft_comments"] = []
    st.session_state["pending_final_draft_comments"] = []
    st.session_state["qc_issue_decisions"] = {}
    st.session_state["pending_interrupt"] = None
    for key in list(st.session_state.keys()):
        if key.startswith("editor_") or key.startswith("edit_"):
            del st.session_state[key]


def get_wf_state() -> Dict[str, Any]:
    return st.session_state["workflow_state"]


def sync_state_to_db(result_state: Dict[str, Any]) -> None:
    """Separate any raw LangGraph interrupts, update session state, and persist clean JSON to SQLite."""
    session_id = st.session_state["session_id"]
    clean_state, interrupt_info = extract_interrupt_info(result_state)
    st.session_state["workflow_state"] = clean_state
    st.session_state["pending_interrupt"] = interrupt_info

    db = get_db_service()
    db.save_workflow_state(session_id, clean_state)

    # Persist draft versions (idempotent insert via UNIQUE constraint check)
    existing_nums = {v.version_number for v in db.get_draft_versions(session_id)}
    for raw_draft in clean_state.get("draft_versions") or []:
        draft = DraftVersion.model_validate(raw_draft)
        if draft.version_number not in existing_nums and not draft.is_frozen:
            try:
                db.save_draft_version(session_id, draft)
            except Exception:
                pass

    # Persist isolated user feedback in separate table
    for raw_fb in clean_state.get("user_feedback") or []:
        db.save_feedback(session_id, UserFeedbackItem.model_validate(raw_fb))

    # Persist QC report if present
    if clean_state.get("qc_report"):
        try:
            db.save_qc_report(session_id, QCReport.model_validate(clean_state["qc_report"]))
        except Exception:
            pass

    # Freeze approval record in DB
    if clean_state.get("is_approved") and clean_state.get("approval_record") and clean_state.get("approved_resume"):
        if not db.get_approval(session_id):
            db.freeze_approval(
                session_id,
                ApprovalRecord.model_validate(clean_state["approval_record"]),
                TailoredResume.model_validate(clean_state["approved_resume"]),
            )

    # Persist ATS report
    if clean_state.get("ats_report"):
        try:
            db.save_ats_report(session_id, FinalATSReport.model_validate(clean_state["ats_report"]))
        except Exception:
            pass


def get_pending_interrupt_info() -> Optional[Dict[str, Any]]:
    """Return structured metadata for the currently paused LangGraph HITL interrupt."""
    wf = get_workflow_engine()
    snapshot = wf.get_state_snapshot(st.session_state["session_id"])
    if snapshot and getattr(snapshot, "tasks", None):
        for task in snapshot.tasks:
            for intr in getattr(task, "interrupts", ()) or ():
                val = getattr(intr, "value", None)
                if isinstance(val, dict):
                    return dict(val)
    return st.session_state.get("pending_interrupt") or (st.session_state.get("workflow_state") or {}).get("pending_interrupt")


def load_session_from_db(session_id: str) -> bool:
    """Restore a saved session from SQLite into Streamlit session state."""
    db = get_db_service()
    loaded = db.load_workflow_state(session_id)
    if not loaded:
        return False
    clean_state, intr_info = extract_interrupt_info(loaded)
    st.session_state["session_id"] = session_id
    st.session_state["workflow_state"] = clean_state
    st.session_state["pending_interrupt"] = intr_info or clean_state.get("pending_interrupt")
    return True


def is_workflow_interrupted_at(expected_type: str) -> bool:
    """Check if the LangGraph checkpointer is currently paused at the expected HITL interrupt."""
    wf = get_workflow_engine()
    snapshot = wf.get_state_snapshot(st.session_state["session_id"])
    if not snapshot or not getattr(snapshot, "tasks", None):
        return False
    for task in snapshot.tasks:
        for intr in getattr(task, "interrupts", ()) or ():
            val = getattr(intr, "value", None)
            if isinstance(val, dict) and val.get("interrupt_type") == expected_type:
                return True
    return False


def get_resume_artifacts(approved_version_id: str, approved_resume: TailoredResume) -> Dict[str, bytes]:
    """Fetch cached DOCX/PDF bytes or regenerate cleanly from pure approved_resume ONLY."""
    wf = get_workflow_engine()
    cached = wf.artifact_cache.get(approved_version_id) or {}
    if "docx" not in cached:
        cached["docx"] = generate_docx_bytes(approved_resume)
    if "pdf" not in cached:
        cached["pdf"] = generate_pdf_bytes(approved_resume)
    wf.artifact_cache[approved_version_id] = cached
    return cached


def render_hero(badge: str, title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="hero-banner">
            <div class="hero-badge">{html.escape(badge)}</div>
            <h1>{html.escape(title)}</h1>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_badge(status: str) -> str:
    cls_map = {
        AgentStatus.COMPLETED.value: "status-completed",
        AgentStatus.RUNNING.value: "status-running",
        AgentStatus.PENDING.value: "status-pending",
        AgentStatus.FAILED.value: "status-failed",
        AgentStatus.SKIPPED.value: "status-skipped",
    }
    css = cls_map.get(status, "status-pending")
    return f'<span class="status-pill {css}">{html.escape(status)}</span>'


def render_keyword_chips(items: List[str], kind: str = "info") -> None:
    if not items:
        st.caption("None identified.")
        return
    css_map = {
        "match": "kw-match",
        "missing": "kw-missing",
        "info": "kw-info",
        "pref": "kw-pref",
    }
    css = css_map.get(kind, "kw-info")
    chips = "".join(f'<span class="kw-chip {css}">{html.escape(str(item))}</span>' for item in items)
    st.markdown(chips, unsafe_allow_html=True)


def render_workflow_stepper(wf_state: Dict[str, Any]) -> None:
    statuses = wf_state.get("agent_statuses") or {}
    steps = [
        ("Upload", "document_processing"),
        ("Agent 1 & 2", "agent_1_resume_analyzer"),
        ("Agent 3 Tailor", "agent_3_resume_tailor"),
        ("Initial Edit", "initial_review"),
        ("Optional QC", "agent_4_quality_checker"),
        ("Human Review", "human_review"),
        ("Freeze", "approval"),
        ("Agent 5 ATS", "agent_5_ats_evaluator"),
        ("Exports", "document_generation"),
    ]
    blocks = []
    for label, key in steps:
        st_val = (statuses.get(key) or {}).get("status", AgentStatus.PENDING.value)
        cls = "step-box"
        if st_val == AgentStatus.COMPLETED.value:
            cls += " step-done"
        elif st_val == AgentStatus.RUNNING.value:
            cls += " step-active"
        elif st_val == AgentStatus.FAILED.value:
            cls += " step-failed"
        elif st_val == AgentStatus.SKIPPED.value:
            cls += " step-skipped"
        blocks.append(f'<div class="{cls}">{html.escape(label)}<br><small>{html.escape(st_val)}</small></div>')
    st.markdown(f'<div class="stepper-row">{"".join(blocks)}</div>', unsafe_allow_html=True)


def render_resume_preview_html(resume: TailoredResume) -> None:
    """Render a crisp HTML document preview containing ONLY pure resume content."""
    info = resume.candidate_info
    contact_parts = [
        html.escape(p)
        for p in (info.email, info.phone, info.location, info.linkedin, info.github, info.portfolio)
        if p and p.strip()
    ]
    parts: List[str] = ['<div class="resume-sheet">']
    parts.append('<div class="resume-sheet-header">')
    parts.append(f'<div class="resume-sheet-name">{html.escape(info.full_name or "Candidate Name")}</div>')
    if info.headline:
        parts.append(f'<div class="resume-sheet-headline">{html.escape(info.headline)}</div>')
    if contact_parts:
        parts.append(f'<div class="resume-sheet-contact">{" &bull; ".join(contact_parts)}</div>')
    parts.append("</div>")

    default_order = ["Summary", "Skills", "Experience", "Projects", "Education", "Certifications", "Achievements"]
    ordered = []
    for sec in list(resume.section_order) + default_order:
        if sec in default_order and sec not in ordered:
            ordered.append(sec)

    for sec in ordered:
        if sec == "Summary" and resume.professional_summary.strip():
            parts.append('<div class="resume-sec-heading">Professional Summary</div>')
            parts.append(f"<p>{html.escape(resume.professional_summary.strip())}</p>")

        elif sec == "Skills" and (resume.technical_skills or resume.soft_skills):
            parts.append('<div class="resume-sec-heading">Skills</div>')
            if resume.technical_skills:
                parts.append(
                    f"<p><strong>Technical Skills:</strong> {html.escape(', '.join(resume.technical_skills))}</p>"
                )
            if resume.soft_skills:
                parts.append(
                    f"<p><strong>Soft Skills:</strong> {html.escape(', '.join(resume.soft_skills))}</p>"
                )

        elif sec == "Experience" and resume.experience:
            parts.append('<div class="resume-sec-heading">Experience</div>')
            for exp in resume.experience:
                title = " | ".join(p for p in (exp.role, exp.company) if p)
                meta = " | ".join(
                    p for p in (f"{exp.start_date} – {exp.end_date}".strip(" –"), exp.location) if p
                )
                parts.append(f'<div class="resume-item-title">{html.escape(title)}</div>')
                if meta:
                    parts.append(f'<div class="resume-item-meta">{html.escape(meta)}</div>')
                if exp.bullets:
                    parts.append("<ul>")
                    for b in exp.bullets:
                        if b.strip():
                            parts.append(f"<li>{html.escape(b.strip())}</li>")
                    parts.append("</ul>")
                if exp.technologies:
                    parts.append(
                        f"<div style='font-size:0.83rem;color:#475569;'><strong>Technologies:</strong> "
                        f"{html.escape(', '.join(exp.technologies))}</div>"
                    )

        elif sec == "Projects" and resume.projects:
            parts.append('<div class="resume-sec-heading">Projects</div>')
            for proj in resume.projects:
                header = " | ".join(p for p in (proj.name, proj.role, proj.date) if p)
                parts.append(f'<div class="resume-item-title">{html.escape(header)}</div>')
                if proj.link:
                    parts.append(f'<div class="resume-item-meta">{html.escape(proj.link)}</div>')
                if proj.description:
                    parts.append(f"<p style='font-size:0.89rem;margin-bottom:0.2rem;'>{html.escape(proj.description)}</p>")
                if proj.bullets:
                    parts.append("<ul>")
                    for b in proj.bullets:
                        if b.strip():
                            parts.append(f"<li>{html.escape(b.strip())}</li>")
                    parts.append("</ul>")
                if proj.technologies:
                    parts.append(
                        f"<div style='font-size:0.83rem;color:#475569;'><strong>Technologies:</strong> "
                        f"{html.escape(', '.join(proj.technologies))}</div>"
                    )

        elif sec == "Education" and resume.education:
            parts.append('<div class="resume-sec-heading">Education</div>')
            for edu in resume.education:
                header = " | ".join(p for p in (edu.degree, edu.institution) if p)
                meta = " | ".join(
                    p for p in (f"{edu.start_date} – {edu.end_date}".strip(" –"), edu.location, edu.gpa_or_honors) if p
                )
                parts.append(f'<div class="resume-item-title">{html.escape(header)}</div>')
                if meta:
                    parts.append(f'<div class="resume-item-meta">{html.escape(meta)}</div>')
                if edu.coursework:
                    parts.append(
                        f"<div style='font-size:0.83rem;color:#475569;'><strong>Coursework:</strong> "
                        f"{html.escape(', '.join(edu.coursework))}</div>"
                    )

        elif sec == "Certifications" and resume.certifications:
            parts.append('<div class="resume-sec-heading">Certifications</div><ul>')
            for cert in resume.certifications:
                line = " | ".join(p for p in (cert.name, cert.issuer, cert.date, cert.credential_id) if p)
                if line:
                    parts.append(f"<li>{html.escape(line)}</li>")
            parts.append("</ul>")

        elif sec == "Achievements" and resume.achievements:
            parts.append('<div class="resume-sec-heading">Achievements</div><ul>')
            for ach in resume.achievements:
                if ach.strip():
                    parts.append(f"<li>{html.escape(ach.strip())}</li>")
            parts.append("</ul>")

    if resume.languages:
        parts.append('<div class="resume-sec-heading">Languages</div>')
        parts.append(f"<p>{html.escape(', '.join(resume.languages))}</p>")

    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def _split_csv(value: str) -> List[str]:
    return [x.strip() for x in (value or "").split(",") if x.strip()]


def _split_lines(value: str) -> List[str]:
    return [x.strip().lstrip("-• ").strip() for x in (value or "").split("\n") if x.strip()]


def render_resume_section_editor(
    resume: TailoredResume,
    *,
    key_prefix: str,
    disabled: bool = False,
) -> TailoredResume:
    """Interactive section-by-section editor returning a pure TailoredResume object."""
    with st.expander("Contact & Header", expanded=False):
        c1, c2 = st.columns(2)
        full_name = c1.text_input("Full Name", value=resume.candidate_info.full_name, key=f"{key_prefix}_name", disabled=disabled)
        headline = c2.text_input("Professional Headline", value=resume.candidate_info.headline, key=f"{key_prefix}_headline", disabled=disabled)
        email = c1.text_input("Email", value=resume.candidate_info.email, key=f"{key_prefix}_email", disabled=disabled)
        phone = c2.text_input("Phone", value=resume.candidate_info.phone, key=f"{key_prefix}_phone", disabled=disabled)
        location = c1.text_input("Location", value=resume.candidate_info.location, key=f"{key_prefix}_loc", disabled=disabled)
        linkedin = c2.text_input("LinkedIn URL", value=resume.candidate_info.linkedin, key=f"{key_prefix}_li", disabled=disabled)
        github = c1.text_input("GitHub URL", value=resume.candidate_info.github, key=f"{key_prefix}_gh", disabled=disabled)
        portfolio = c2.text_input("Portfolio URL", value=resume.candidate_info.portfolio, key=f"{key_prefix}_pf", disabled=disabled)

    with st.expander("Professional Summary", expanded=True):
        summary = st.text_area(
            "Summary",
            value=resume.professional_summary,
            height=115,
            key=f"{key_prefix}_summary",
            disabled=disabled,
        )

    with st.expander("Skills", expanded=False):
        tech_str = st.text_area(
            "Technical Skills (comma-separated)",
            value=", ".join(resume.technical_skills),
            height=80,
            key=f"{key_prefix}_tech",
            disabled=disabled,
        )
        soft_str = st.text_area(
            "Soft Skills (comma-separated)",
            value=", ".join(resume.soft_skills),
            height=68,
            key=f"{key_prefix}_soft",
            disabled=disabled,
        )

    edited_experience: List[ExperienceItem] = []
    with st.expander(f"Experience ({len(resume.experience)} role(s))", expanded=False):
        for i, exp in enumerate(resume.experience):
            st.markdown(f"**Role {i + 1}: {exp.role or 'Untitled'}**")
            ec1, ec2, ec3, ec4 = st.columns([2, 2, 1, 1])
            role = ec1.text_input("Role", value=exp.role, key=f"{key_prefix}_exp_role_{i}", disabled=disabled)
            company = ec2.text_input("Company", value=exp.company, key=f"{key_prefix}_exp_co_{i}", disabled=disabled)
            start_d = ec3.text_input("Start", value=exp.start_date, key=f"{key_prefix}_exp_sd_{i}", disabled=disabled)
            end_d = ec4.text_input("End", value=exp.end_date, key=f"{key_prefix}_exp_ed_{i}", disabled=disabled)
            exp_loc = st.text_input("Location", value=exp.location, key=f"{key_prefix}_exp_loc_{i}", disabled=disabled)
            bullets_txt = st.text_area(
                "Bullet points (one per line)",
                value="\n".join(exp.bullets),
                height=110,
                key=f"{key_prefix}_exp_bul_{i}",
                disabled=disabled,
            )
            tech_exp = st.text_input(
                "Technologies (comma-separated)",
                value=", ".join(exp.technologies),
                key=f"{key_prefix}_exp_tech_{i}",
                disabled=disabled,
            )
            edited_experience.append(
                ExperienceItem(
                    role=role,
                    company=company,
                    location=exp_loc,
                    start_date=start_d,
                    end_date=end_d,
                    bullets=_split_lines(bullets_txt),
                    technologies=_split_csv(tech_exp),
                )
            )
            st.divider()

    edited_projects: List[ProjectItem] = []
    with st.expander(f"Projects ({len(resume.projects)} item(s))", expanded=False):
        for i, proj in enumerate(resume.projects):
            pc1, pc2, pc3 = st.columns([2, 1, 1])
            p_name = pc1.text_input("Project Name", value=proj.name, key=f"{key_prefix}_pr_name_{i}", disabled=disabled)
            p_role = pc2.text_input("Role", value=proj.role, key=f"{key_prefix}_pr_role_{i}", disabled=disabled)
            p_date = pc3.text_input("Date", value=proj.date, key=f"{key_prefix}_pr_date_{i}", disabled=disabled)
            p_desc = st.text_area("Description", value=proj.description, height=68, key=f"{key_prefix}_pr_desc_{i}", disabled=disabled)
            p_bul = st.text_area("Bullets (one per line)", value="\n".join(proj.bullets), height=80, key=f"{key_prefix}_pr_bul_{i}", disabled=disabled)
            p_tech = st.text_input("Technologies (comma-separated)", value=", ".join(proj.technologies), key=f"{key_prefix}_pr_tech_{i}", disabled=disabled)
            edited_projects.append(
                ProjectItem(
                    name=p_name,
                    role=p_role,
                    date=p_date,
                    link=proj.link,
                    description=p_desc,
                    bullets=_split_lines(p_bul),
                    technologies=_split_csv(p_tech),
                )
            )
            st.divider()

    edited_education: List[EducationItem] = []
    with st.expander(f"Education ({len(resume.education)} entry/entries)", expanded=False):
        for i, edu in enumerate(resume.education):
            dc1, dc2 = st.columns(2)
            deg = dc1.text_input("Degree", value=edu.degree, key=f"{key_prefix}_ed_deg_{i}", disabled=disabled)
            inst = dc2.text_input("Institution", value=edu.institution, key=f"{key_prefix}_ed_inst_{i}", disabled=disabled)
            dc3, dc4, dc5 = st.columns(3)
            e_sd = dc3.text_input("Start", value=edu.start_date, key=f"{key_prefix}_ed_sd_{i}", disabled=disabled)
            e_ed = dc4.text_input("End", value=edu.end_date, key=f"{key_prefix}_ed_ed_{i}", disabled=disabled)
            gpa = dc5.text_input("GPA / Honors", value=edu.gpa_or_honors, key=f"{key_prefix}_ed_gpa_{i}", disabled=disabled)
            cw = st.text_input("Coursework (comma-separated)", value=", ".join(edu.coursework), key=f"{key_prefix}_ed_cw_{i}", disabled=disabled)
            edited_education.append(
                EducationItem(
                    degree=deg,
                    institution=inst,
                    location=edu.location,
                    start_date=e_sd,
                    end_date=e_ed,
                    gpa_or_honors=gpa,
                    coursework=_split_csv(cw),
                )
            )

    edited_certs: List[CertificationItem] = []
    with st.expander(f"Certifications ({len(resume.certifications)})", expanded=False):
        for i, cert in enumerate(resume.certifications):
            cc1, cc2, cc3 = st.columns([2, 2, 1])
            c_name = cc1.text_input("Certification", value=cert.name, key=f"{key_prefix}_ct_name_{i}", disabled=disabled)
            c_iss = cc2.text_input("Issuer", value=cert.issuer, key=f"{key_prefix}_ct_iss_{i}", disabled=disabled)
            c_dt = cc3.text_input("Date", value=cert.date, key=f"{key_prefix}_ct_dt_{i}", disabled=disabled)
            edited_certs.append(CertificationItem(name=c_name, issuer=c_iss, date=c_dt, credential_id=cert.credential_id))

    with st.expander("Achievements & Languages", expanded=False):
        ach_txt = st.text_area(
            "Achievements (one per line)",
            value="\n".join(resume.achievements),
            height=80,
            key=f"{key_prefix}_ach",
            disabled=disabled,
        )
        lang_txt = st.text_input(
            "Languages (comma-separated)",
            value=", ".join(resume.languages),
            key=f"{key_prefix}_lang",
            disabled=disabled,
        )

    return TailoredResume(
        candidate_info=CandidateInfo(
            full_name=full_name,
            headline=headline,
            email=email,
            phone=phone,
            location=location,
            linkedin=linkedin,
            github=github,
            portfolio=portfolio,
        ),
        professional_summary=summary,
        technical_skills=_split_csv(tech_str),
        soft_skills=_split_csv(soft_str),
        experience=edited_experience,
        education=edited_education,
        projects=edited_projects,
        certifications=edited_certs,
        achievements=_split_lines(ach_txt),
        languages=_split_csv(lang_txt),
        section_order=list(resume.section_order),
    )
