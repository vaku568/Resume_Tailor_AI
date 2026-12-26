"""Page 7: Optional Gemini Quality Check (Agent 4)."""

from __future__ import annotations

import streamlit as st

from models.schemas import QCReport
from ui.components import (
    get_wf_state,
    get_workflow_engine,
    is_workflow_interrupted_at,
    render_hero,
    sync_state_to_db,
)


def render() -> None:
    render_hero(
        "Step 3 • Optional Agent 4 Audit",
        "Optional Gemini Quality Check",
        "Run automated QA for grammar, accuracy, unsupported claims, repetition, keyword stuffing, and formatting — or skip straight to Human Approval.",
    )

    wf_state = get_wf_state()
    if not wf_state.get("current_resume"):
        st.info("Generate a tailored resume first on **Resume Upload**.")
        return

    is_frozen = bool(wf_state.get("is_approved"))
    at_initial = is_workflow_interrupted_at("initial_review")
    at_human = is_workflow_interrupted_at("human_review")

    # Option A vs Option B buttons
    if not is_frozen:
        col_a, col_b = st.columns(2)
        if col_a.button(
            "Option A: Run Gemini QC (Agent 4)",
            type="primary",
            disabled=not (at_initial or at_human),
            use_container_width=True,
        ):
            wf = get_workflow_engine()
            with st.spinner("Running Agent 4 — Quality Checker..."):
                result = wf.resume(
                    session_id=st.session_state["session_id"],
                    payload={"action": "run_qc"},
                )
                sync_state_to_db(result)
            st.rerun()

        if col_b.button(
            "Option B: Skip Automated QC → Human Final Review",
            disabled=not (at_initial or at_human),
            use_container_width=True,
        ):
            if at_initial:
                wf = get_workflow_engine()
                result = wf.resume(
                    session_id=st.session_state["session_id"],
                    payload={"action": "skip_qc"},
                )
                sync_state_to_db(result)
            st.session_state["active_page"] = "Human Approval"
            st.rerun()

    if wf_state.get("qc_skipped") and not wf_state.get("qc_report"):
        st.warning("Automated Gemini QC was skipped by the user. Human final review is unblocked.")

    if wf_state.get("error_message") and not wf_state.get("qc_report"):
        st.warning(wf_state["error_message"])

    raw_qc = wf_state.get("qc_report")
    if not raw_qc:
        st.info("No QC report generated yet. Choose **Option A** to run Agent 4 or **Option B** to proceed directly to **Human Approval**.")
        return

    report = QCReport.model_validate(raw_qc)
    st.markdown("---")
    m1, m2, m3 = st.columns(3)
    m1.markdown(
        f'<div class="score-card"><div class="score-value">{report.qc_score}/100</div>'
        f'<div class="score-label">Gemini QC Score</div></div>',
        unsafe_allow_html=True,
    )
    m2.markdown(
        f'<div class="score-card"><div class="score-value">{len(report.issues)}</div>'
        f'<div class="score-label">Issues Flagged</div></div>',
        unsafe_allow_html=True,
    )
    accepted_count = sum(
        1
        for iss in report.issues
        if st.session_state.get("qc_issue_decisions", {}).get(iss.id, iss.decision) == "accepted"
    )
    m3.markdown(
        f'<div class="score-card"><div class="score-value">{accepted_count}</div>'
        f'<div class="score-label">Suggestions Accepted</div></div>',
        unsafe_allow_html=True,
    )

    if report.overall_assessment:
        st.markdown("### Overall Assessment")
        st.write(report.overall_assessment)

    if report.passed_checks:
        with st.expander(f"Passed Checks ({len(report.passed_checks)})", expanded=False):
            for chk in report.passed_checks:
                st.success(chk)

    st.markdown("### Identified Issues & Suggested Improvements")
    decisions_map = dict(st.session_state.get("qc_issue_decisions") or {})
    if not report.issues:
        st.success("No issues flagged by Agent 4!")
    else:
        for iss in report.issues:
            sev_color = {"high": "🔴", "medium": "🟠", "low": "🟡"}.get(iss.severity, "⚪")
            with st.container(border=True):
                left, right = st.columns([4, 1])
                with left:
                    st.markdown(
                        f"**{sev_color} {iss.category.replace('_', ' ').title()}** • Section: `{iss.section}` • Severity: `{iss.severity.upper()}`"
                    )
                    st.write(iss.description)
                    st.caption(f"**Suggested Fix:** {iss.suggested_fix}")
                with right:
                    current_dec = decisions_map.get(iss.id, iss.decision)
                    options = ["pending", "accepted", "rejected"]
                    choice = st.radio(
                        "Decision",
                        options=options,
                        index=options.index(current_dec) if current_dec in options else 0,
                        key=f"qc_dec_{iss.id}",
                        disabled=is_frozen,
                    )
                    decisions_map[iss.id] = choice
        st.session_state["qc_issue_decisions"] = decisions_map

    if report.general_suggestions:
        st.markdown("### General Suggestions")
        for s in report.general_suggestions:
            st.markdown(f"- {s}")

    if not is_frozen and at_human:
        st.markdown("---")
        c1, c2 = st.columns(2)
        accepted_fixes = [
            f"[{iss.section}] {iss.suggested_fix}"
            for iss in report.issues
            if decisions_map.get(iss.id, iss.decision) == "accepted"
        ]
        if c1.button(
            f"Send {len(accepted_fixes)} Accepted Fix(es) to Agent 3",
            type="primary",
            disabled=(len(accepted_fixes) == 0 or bool(wf_state.get("revision_limit_reached"))),
            use_container_width=True,
        ):
            wf = get_workflow_engine()
            with st.spinner("Applying accepted QC corrections via Agent 3..."):
                result = wf.resume(
                    session_id=st.session_state["session_id"],
                    payload={
                        "action": "revise_final",
                        "qc_decisions": decisions_map,
                        "accepted_qc_fixes": accepted_fixes,
                    },
                )
                sync_state_to_db(result)
            st.session_state["active_page"] = "Human Approval"
            st.rerun()

        if c2.button("Continue to Human Final Approval", use_container_width=True):
            st.session_state["active_page"] = "Human Approval"
            st.rerun()
