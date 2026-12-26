"""Page 8: Human-in-the-Loop Final Review & Approval Freeze."""

from __future__ import annotations

import streamlit as st

from models.schemas import ApprovalRecord, QCReport, TailoredResume
from ui.components import (
    get_pending_interrupt_info,
    get_settings,
    get_wf_state,
    get_workflow_engine,
    is_workflow_interrupted_at,
    render_hero,
    render_resume_preview_html,
    render_resume_section_editor,
    sync_state_to_db,
)


def render() -> None:
    render_hero(
        "Step 4 • Mandatory Human Approval Gate",
        "Human-in-the-Loop Final Review",
        "Agent 5 (ATS Evaluation) is strictly blocked until you approve and freeze this resume version.",
    )

    wf_state = get_wf_state()
    if not wf_state.get("current_resume"):
        st.info("No tailored resume draft available yet. Start on **Resume Upload**.")
        return

    settings = get_settings()
    is_frozen = bool(wf_state.get("is_approved"))

    if is_frozen and wf_state.get("approval_record"):
        rec = ApprovalRecord.model_validate(wf_state["approval_record"])
        st.markdown(
            f"""
            <div class="frozen-banner">
                <strong>✅ Resume Approved &amp; Frozen</strong><br>
                Version ID: <code>{rec.approved_version_id}</code> &bull;
                Approved At (UTC): <code>{rec.approved_at}</code> &bull;
                SHA-256: <code>{rec.content_sha256[:16]}...</code><br>
                Further modifications are locked to preserve audit integrity.
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_resume_preview_html(TailoredResume.model_validate(wf_state["approved_resume"]))
        return

    # If still at initial_review interrupt, allow quick transition or notify clearly
    if is_workflow_interrupted_at("initial_review"):
        st.warning(
            "You are currently at the **Initial Resume Review** pause. "
            "You can skip optional QC right here to enter Final Human Review."
        )
        if st.button("Skip Optional QC & Enter Final Review", type="primary"):
            wf = get_workflow_engine()
            result = wf.resume(
                session_id=st.session_state["session_id"],
                payload={"action": "skip_qc"},
            )
            sync_state_to_db(result)
            st.rerun()
        return

    rev_count = int(wf_state.get("revision_count", 0))
    max_revs = int(wf_state.get("max_revisions", settings.max_revisions))
    limit_reached = rev_count >= max_revs
    current_resume = TailoredResume.model_validate(wf_state["current_resume"])
    version_num = int(wf_state.get("current_version_number", 1))

    c_info1, c_info2, c_info3 = st.columns(3)
    c_info1.metric("Current Draft", f"v{version_num}")
    c_info2.metric("Revisions Used", f"{rev_count} / {max_revs}")
    c_info3.metric("ATS Gate", "Locked Until Approved")
    intr_info = get_pending_interrupt_info()
    if intr_info and intr_info.get("interrupt_type") == "human_review":
        st.info(f"**Paused at Final Human Review Checkpoint:** {intr_info.get('message', '')}")

    if limit_reached:
        st.warning(
            f"Revision limit ({max_revs}) reached. You may still edit sections manually or approve the resume."
        )

    tabs = st.tabs(["Preview & Decision", "Edit Resume Sections", "QC Summary & Separate Comments"])

    with tabs[1]:
        st.markdown("### Manual Section Editing (Pure Resume Content)")
        edited_resume = render_resume_section_editor(
            current_resume,
            key_prefix=f"final_v{version_num}",
            disabled=False,
        )

    with tabs[2]:
        if wf_state.get("qc_report"):
            qc = QCReport.model_validate(wf_state["qc_report"])
            st.info(f"Optional Gemini QC Score: **{qc.qc_score}/100** ({len(qc.issues)} issue(s)).")
            for iss in qc.issues:
                st.markdown(f"- **[{iss.severity.upper()} | {iss.section}]** {iss.description} *(Decision: {iss.decision})*")
        else:
            st.caption("Optional Gemini QC was skipped or not run.")

        st.markdown("### Separate Reviewer Comments / Revision Instructions")
        st.caption("Stored independently from resume content. Never exported into DOCX or PDF.")
        rev_instruction = st.text_area(
            "Revision instructions (sent to Agent 3 ONLY if you click Request Revision)",
            key="final_revision_instruction_box",
            height=100,
            placeholder="e.g., Make the second role's bullets more concise and emphasize cloud reliability.",
        )
        reviewer_note = st.text_input(
            "Internal approval note (optional, never added to resume)",
            key="final_reviewer_note_box",
            placeholder="e.g., Verified all metrics and dates against original resume.",
        )

    with tabs[0]:
        st.markdown("### Final Resume Preview")
        render_resume_preview_html(edited_resume)

    st.markdown("---")
    st.markdown("### Post-Approval ATS Evaluation Options")
    opt1, opt2 = st.columns(2)
    include_gemini_ats = opt1.checkbox(
        "Also include optional Gemini qualitative ATS assessment (Agent 5)",
        value=False,
        help="Runs alongside the deterministic Custom Python ATS Engine.",
    )
    ext_list = settings.configured_external_ats()
    include_external_ats = opt2.checkbox(
        f"Run configured external ATS adapters ({', '.join(ext_list) if ext_list else 'none configured'})",
        value=bool(ext_list),
        disabled=not bool(ext_list),
    )

    at_human = is_workflow_interrupted_at("human_review")
    act1, act2 = st.columns(2)

    if act1.button(
        "Request Revision (Send Instructions to Agent 3)",
        disabled=(not at_human or limit_reached),
        use_container_width=True,
    ):
        text = (st.session_state.get("final_revision_instruction_box") or "").strip()
        if not text:
            st.error("Add revision instructions in the **QC Summary & Separate Comments** tab first.")
        else:
            manual_changed = edited_resume.model_dump() != current_resume.model_dump()
            wf = get_workflow_engine()
            with st.spinner("Generating revised draft with Agent 3..."):
                result = wf.resume(
                    session_id=st.session_state["session_id"],
                    payload={
                        "action": "revise_final",
                        "updated_resume": edited_resume.model_dump() if manual_changed else None,
                        "instructions": [{"target_section": "General", "instruction": text}],
                    },
                )
                sync_state_to_db(result)
            if result.get("error_message"):
                st.error(result["error_message"])
            else:
                st.success("Revised draft generated! Please review again.")
                st.rerun()

    if act2.button(
        "✅ Approve, Freeze Resume & Run Agent 5 ATS Evaluation",
        type="primary",
        disabled=not at_human,
        use_container_width=True,
    ):
        manual_changed = edited_resume.model_dump() != current_resume.model_dump()
        wf = get_workflow_engine()
        with st.spinner("Freezing approved resume, running Agent 5 ATS Evaluation, and generating DOCX/PDF..."):
            result = wf.resume(
                session_id=st.session_state["session_id"],
                payload={
                    "action": "approve",
                    "updated_resume": edited_resume.model_dump() if manual_changed else None,
                    "reviewer_note": (st.session_state.get("final_reviewer_note_box") or "").strip(),
                    "include_gemini_ats": include_gemini_ats,
                    "include_external_ats": include_external_ats,
                    "qc_decisions": st.session_state.get("qc_issue_decisions") or {},
                },
            )
            sync_state_to_db(result)
        if result.get("has_failure"):
            st.error(result.get("error_message") or "Post-approval step encountered an error.")
        else:
            st.success("Resume approved, frozen, evaluated by Agent 5, and exported to DOCX/PDF!")
            st.session_state["active_page"] = "ATS Evaluation Report"
            st.rerun()
