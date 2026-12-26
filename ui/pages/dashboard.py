"""Page 1: Dashboard & Workflow Overview."""

from __future__ import annotations

import streamlit as st

from models.schemas import AgentStatus
from ui.components import (
    get_db_service,
    get_settings,
    get_wf_state,
    load_session_from_db,
    render_hero,
    render_status_badge,
    render_workflow_stepper,
    reset_workflow_session,
)


def render() -> None:
    render_hero(
        "Version 2.1 • Five-Agent LangGraph System",
        "Resume Tailor Agentic AI Dashboard",
        "Human-controlled multi-agent pipeline: analyze, tailor without fabrication, optionally QC, approve & freeze, evaluate ATS, and export clean DOCX/PDF.",
    )

    settings = get_settings()
    summary = settings.safe_summary()
    wf_state = get_wf_state()
    statuses = wf_state.get("agent_statuses") or {}

    # Top KPI cards
    completed_count = sum(1 for s in statuses.values() if s.get("status") == AgentStatus.COMPLETED.value)
    failed_count = sum(1 for s in statuses.values() if s.get("status") == AgentStatus.FAILED.value)
    draft_count = len(wf_state.get("draft_versions") or [])
    rev_count = int(wf_state.get("revision_count", 0))
    max_revs = int(wf_state.get("max_revisions", settings.max_revisions))

    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(
        f'<div class="score-card"><div class="score-value">{completed_count}/{len(statuses) or 11}</div>'
        f'<div class="score-label">Pipeline Steps Completed</div></div>',
        unsafe_allow_html=True,
    )
    c2.markdown(
        f'<div class="score-card"><div class="score-value">{draft_count}</div>'
        f'<div class="score-label">Draft Versions Saved</div></div>',
        unsafe_allow_html=True,
    )
    c3.markdown(
        f'<div class="score-card"><div class="score-value">{rev_count}/{max_revs}</div>'
        f'<div class="score-label">Revisions Used</div></div>',
        unsafe_allow_html=True,
    )
    ats_score = ((wf_state.get("ats_report") or {}).get("custom_ats") or {}).get("overall_score")
    ats_label = f"{ats_score:.1f}%" if ats_score is not None else ("Locked" if not wf_state.get("is_approved") else "Pending")
    c4.markdown(
        f'<div class="score-card"><div class="score-value">{ats_label}</div>'
        f'<div class="score-label">Est. Custom ATS Score</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown("### Workflow Progress")
    render_workflow_stepper(wf_state)

    if failed_count:
        st.error(
            f"{failed_count} step(s) reported an error. Visit **Agent Execution Status** for details."
        )

    # Configuration status & quick actions
    left, right = st.columns([3, 2])
    with left:
        st.markdown("### Five-Agent Architecture Status")
        five_agents = [
            "agent_1_resume_analyzer",
            "agent_2_job_analyzer",
            "agent_3_resume_tailor",
            "agent_4_quality_checker",
            "agent_5_ats_evaluator",
        ]
        for key in five_agents:
            info = statuses.get(key) or {}
            badge = render_status_badge(info.get("status", AgentStatus.PENDING.value))
            msg = info.get("message") or info.get("error") or "Waiting to execute."
            st.markdown(
                f"""
                <div class="rt-card" style="padding:0.75rem 1rem;">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                        <span class="rt-card-title" style="margin:0;">{info.get('display_name', key)}</span>
                        {badge}
                    </div>
                    <div class="rt-muted" style="margin-top:0.25rem;">{msg}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with right:
        st.markdown("### System Configuration")
        if summary["gemini_configured"]:
            st.success(f"Gemini API key configured • Model: `{summary['gemini_model']}`")
        else:
            st.error("Gemini API key is not configured yet.")
            for issue in summary["validation_issues"]:
                st.caption(f"• {issue}")

        ext = summary["external_ats_providers"]
        st.markdown(
            f"""
            <div class="rt-card">
                <div class="rt-card-title">Runtime Controls</div>
                <div class="rt-muted">
                    • Upload limit: <strong>{summary['max_upload_size_mb']} MB</strong> (PDF / DOCX)<br>
                    • Max revisions: <strong>{summary['max_revisions']}</strong><br>
                    • External ATS adapters: <strong>{', '.join(ext) if ext else 'None configured (optional)'}</strong><br>
                    • Custom Python ATS engine: <strong>Always enabled (post-approval)</strong>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("### Quick Actions")
        col_a, col_b = st.columns(2)
        if col_a.button("Start / Upload Resume", type="primary", use_container_width=True):
            st.session_state["active_page"] = "Resume Upload"
            st.rerun()
        if col_b.button("New Session", use_container_width=True):
            reset_workflow_session()
            st.rerun()

        # Recent saved sessions from SQLite
        db = get_db_service()
        sessions = db.list_sessions(limit=5)
        if sessions:
            st.markdown("### Recent Saved Sessions")
            for sess in sessions:
                tag = "Frozen" if sess["is_frozen"] else "Draft"
                label = f"{sess['resume_filename'] or sess['session_id']} ({tag})"
                if st.button(label, key=f"load_sess_{sess['session_id']}", use_container_width=True):
                    if load_session_from_db(sess["session_id"]):
                        st.rerun()
