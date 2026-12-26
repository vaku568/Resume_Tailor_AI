"""Page 3: Agent Execution Status & Audit Log."""

from __future__ import annotations

import streamlit as st

from models.schemas import AgentStatus
from ui.components import (
    get_wf_state,
    get_workflow_engine,
    render_hero,
    render_status_badge,
    render_workflow_stepper,
    sync_state_to_db,
)


def render() -> None:
    render_hero(
        "Live Orchestration Telemetry",
        "Agent Execution Status",
        "Track every LangGraph node and AI agent across Pending, Running, Completed, Failed, and Skipped states.",
    )

    wf_state = get_wf_state()
    render_workflow_stepper(wf_state)

    mode = wf_state.get("analysis_execution_mode")
    if mode:
        fallback_note = " (auto-fallback triggered from parallel)" if wf_state.get("fallback_used") else ""
        st.caption(f"Analysis execution mode: **`{mode.upper()}`**{fallback_note}")

    if wf_state.get("error_message"):
        st.error(f"**Execution Error Detail:** {wf_state['error_message']}")

    statuses = wf_state.get("agent_statuses") or {}
    has_failed_analysis = any(
        (statuses.get(k) or {}).get("status") == AgentStatus.FAILED.value
        for k in ("agent_1_resume_analyzer", "agent_2_job_analyzer", "agent_3_resume_tailor")
    )
    if has_failed_analysis and wf_state.get("parsed_document") and not wf_state.get("is_approved"):
        if st.button(
            "Retry Failed Agent(s) Only (Preserves Completed Outputs)",
            type="primary",
            key="retry_failed_status_btn",
            use_container_width=True,
        ):
            wf = get_workflow_engine()
            with st.spinner("Retrying only the failed agent(s) sequentially..."):
                result = wf.retry_failed_agents(
                    session_id=st.session_state["session_id"],
                    current_state=wf_state,
                )
                sync_state_to_db(result)
            st.rerun()

    order = [
        "document_processing",
        "agent_1_resume_analyzer",
        "agent_2_job_analyzer",
        "agent_3_resume_tailor",
        "initial_review",
        "agent_4_quality_checker",
        "human_review",
        "revision",
        "approval",
        "agent_5_ats_evaluator",
        "document_generation",
    ]

    st.markdown("### Pipeline Node Status")
    for key in order:
        info = statuses.get(key)
        if not info:
            continue
        status_val = info.get("status", AgentStatus.PENDING.value)
        badge = render_status_badge(status_val)
        duration = info.get("duration_seconds")
        dur_text = f"{duration:.2f}s" if isinstance(duration, (int, float)) else "—"
        msg = info.get("message") or ""
        err = info.get("error") or ""
        detail_html = (
            f'<div style="color:#991B1B;font-size:0.84rem;margin-top:0.25rem;"><strong>Error:</strong> {err}</div>'
            if err
            else ""
        )
        st.markdown(
            f"""
            <div class="rt-card" style="padding:0.8rem 1rem;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:0.8rem;">
                    <div>
                        <span class="rt-card-title">{info.get('display_name', key)}</span>
                        <span class="rt-muted" style="margin-left:0.6rem;">Duration: {dur_text}</span>
                    </div>
                    {badge}
                </div>
                {f'<div class="rt-muted" style="margin-top:0.25rem;">{msg}</div>' if msg else ''}
                {detail_html}
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("### Execution Event Log")
    logs = wf_state.get("execution_log") or []
    if not logs:
        st.info("No execution events recorded yet. Start from **Resume Upload**.")
    else:
        for entry in reversed(logs):
            st.markdown(
                f"- `{entry.get('timestamp', '')[:19]}` • **{entry.get('step', '')}** "
                f"({entry.get('status', '')}): {entry.get('message', '')}"
            )
