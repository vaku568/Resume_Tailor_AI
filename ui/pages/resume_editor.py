"""Page 6: Initial Resume Editor, Complete Preview & Version History.

Maintains strict separation between:
A. Pure Resume Content (`TailoredResume`)
B. User Comments & Editing Instructions (sent to Agent 3 as directives ONLY)
"""

from __future__ import annotations

import streamlit as st

from models.schemas import DraftVersion, TailoredResume, TailoringChangeMetadata, UserFeedbackItem
from ui.components import (
    get_pending_interrupt_info,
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
        "Step 2 • Mandatory Initial Review",
        "Resume Editor & Preview",
        "Preview the full tailored resume, edit individual sections, add separate editing instructions for Agent 3, and track every draft version.",
    )

    wf_state = get_wf_state()
    if not wf_state.get("current_resume"):
        st.info("No tailored resume draft yet. Upload a resume and run the pipeline on **Resume Upload**.")
        return

    is_frozen = bool(wf_state.get("is_approved"))
    if is_frozen:
        approval_id = (wf_state.get("approval_record") or {}).get("approved_version_id", "")
        st.markdown(
            f'<div class="frozen-banner"><strong>Read-Only Frozen Resume ({approval_id}):</strong> '
            'This resume has been approved and locked against modifications.</div>',
            unsafe_allow_html=True,
        )

    st.markdown(
        '<div class="isolation-note"><strong>Data Separation Guarantee:</strong> '
        'Resume Content (Structure A) and User Comments / Editing Instructions (Structure B) are stored independently. '
        'Comments are <strong>never</strong> inserted directly into your resume; they are sent to Agent 3 strictly as editing directives.</div>',
        unsafe_allow_html=True,
    )

    current_resume = TailoredResume.model_validate(wf_state["current_resume"])
    version_num = int(wf_state.get("current_version_number", 1))
    st.caption(f"Active Draft: **v{version_num}** • Revisions used: **{wf_state.get('revision_count', 0)}/{wf_state.get('max_revisions', 5)}**")
    intr_info = get_pending_interrupt_info()
    if not is_frozen and intr_info and intr_info.get("interrupt_type") == "initial_review":
        st.info(f"**Paused at Initial Human Review Checkpoint:** {intr_info.get('message', '')}")

    # Agent 3 non-fabrication change summary (internal metadata, kept separate)
    if wf_state.get("tailoring_metadata"):
        meta = TailoringChangeMetadata.model_validate(wf_state["tailoring_metadata"])
        with st.expander("Agent 3 Tailoring Summary & Non-Fabrication Report (Internal Only)", expanded=False):
            st.success(meta.non_fabrication_confirmation)
            if meta.summary_of_changes:
                st.markdown("**Changes Made:**")
                for c in meta.summary_of_changes:
                    st.markdown(f"- {c}")
            if meta.keywords_incorporated:
                st.markdown("**Supported Keywords Incorporated:** " + ", ".join(meta.keywords_incorporated))
            if meta.missing_jd_requirements_not_added:
                st.warning(
                    "**JD Requirements Excluded (Not Supported by Original Resume):** "
                    + ", ".join(meta.missing_jd_requirements_not_added)
                )

    tabs = st.tabs(["Edit Sections & Preview", "Full Document Preview", "Version History"])

    with tabs[0]:
        col_edit, col_comments = st.columns([3, 2])
        with col_edit:
            st.markdown("### A. Resume Content (Pure & Export-Safe)")
            edited_resume = render_resume_section_editor(
                current_resume,
                key_prefix=f"init_v{version_num}",
                disabled=is_frozen,
            )
            if not is_frozen and st.button("Save Manual Edits as New Draft Version", use_container_width=True):
                new_ver = version_num + 1
                new_draft = DraftVersion(
                    version_number=new_ver,
                    version_label=f"v{new_ver} — Manual Edit",
                    source="manual_edit",
                    resume_content=edited_resume,
                    change_notes=["Saved manual section edits by user."],
                )
                updated_state = dict(wf_state)
                updated_state["current_resume"] = edited_resume.model_dump()
                updated_state["current_version_number"] = new_ver
                updated_state["draft_versions"] = list(wf_state.get("draft_versions") or []) + [new_draft.model_dump()]
                sync_state_to_db(updated_state)
                st.success(f"Saved manual edits as **v{new_ver}**.")
                st.rerun()

        with col_comments:
            st.markdown("### B. User Comments & Instructions (Separate)")
            with st.form("initial_feedback_form", clear_on_submit=True):
                target_sec = st.selectbox(
                    "Target Section",
                    ["General", "Summary", "Skills", "Experience", "Projects", "Education", "Certifications", "Achievements"],
                )
                note_text = st.text_area(
                    "Editing instruction for Agent 3",
                    placeholder="e.g., Tighten the summary to 2 sentences focusing on distributed Python backends.",
                    height=95,
                    disabled=is_frozen,
                )
                add_note = st.form_submit_button("Add Instruction (Not Added to Resume)", disabled=is_frozen)
                if add_note and note_text.strip():
                    st.session_state["pending_initial_draft_comments"].append(
                        {"target_section": target_sec, "instruction": note_text.strip()}
                    )
                    st.success("Instruction queued separately from resume content.")

            queued = st.session_state.get("pending_initial_draft_comments") or []
            if queued:
                st.markdown("**Queued Instructions for Next Agent 3 Run:**")
                for idx, item in enumerate(queued):
                    st.info(f"[{item['target_section']}] {item['instruction']}")
                if st.button("Clear Queued Instructions", disabled=is_frozen):
                    st.session_state["pending_initial_draft_comments"] = []
                    st.rerun()

            past_fb = [
                UserFeedbackItem.model_validate(x)
                for x in (wf_state.get("user_feedback") or [])
                if x.get("stage") == "initial_review"
            ]
            if past_fb:
                with st.expander(f"Instruction History ({len(past_fb)})", expanded=False):
                    for fb in reversed(past_fb):
                        sent = "Sent to Agent 3" if fb.sent_to_agent3 else "Saved note"
                        st.markdown(f"- **[{fb.target_section}]** {fb.instruction} *({sent})*")

        # Workflow actions if paused at initial_review
        if not is_frozen:
            st.markdown("---")
            st.markdown("### Next Step Routing")
            at_initial_interrupt = is_workflow_interrupted_at("initial_review")
            b1, b2, b3 = st.columns(3)

            if b1.button(
                "Send Edits & Instructions to Agent 3",
                type="secondary",
                disabled=not at_initial_interrupt,
                use_container_width=True,
            ):
                instructions = list(st.session_state.get("pending_initial_draft_comments") or [])
                manual_changed = edited_resume.model_dump() != current_resume.model_dump()
                wf = get_workflow_engine()
                with st.spinner("Sending separate instructions to Agent 3 for revision..."):
                    result = wf.resume(
                        session_id=st.session_state["session_id"],
                        payload={
                            "action": "revise_initial",
                            "updated_resume": edited_resume.model_dump() if manual_changed else None,
                            "instructions": instructions,
                        },
                    )
                    st.session_state["pending_initial_draft_comments"] = []
                    sync_state_to_db(result)
                if result.get("error_message"):
                    st.error(result["error_message"])
                else:
                    st.success("Agent 3 generated a revised draft! Review it below.")
                    st.rerun()

            if b2.button(
                "Proceed to Optional Gemini QC (Agent 4)",
                type="primary",
                disabled=not at_initial_interrupt,
                use_container_width=True,
            ):
                instructions = list(st.session_state.get("pending_initial_draft_comments") or [])
                manual_changed = edited_resume.model_dump() != current_resume.model_dump()
                wf = get_workflow_engine()
                with st.spinner("Running optional Agent 4 — Gemini Quality Checker..."):
                    result = wf.resume(
                        session_id=st.session_state["session_id"],
                        payload={
                            "action": "run_qc",
                            "updated_resume": edited_resume.model_dump() if manual_changed else None,
                            "instructions": instructions,
                        },
                    )
                    st.session_state["pending_initial_draft_comments"] = []
                    sync_state_to_db(result)
                st.session_state["active_page"] = "Optional Quality Check"
                st.rerun()

            if b3.button(
                "Skip QC → Human Final Review",
                disabled=not at_initial_interrupt,
                use_container_width=True,
            ):
                instructions = list(st.session_state.get("pending_initial_draft_comments") or [])
                manual_changed = edited_resume.model_dump() != current_resume.model_dump()
                wf = get_workflow_engine()
                result = wf.resume(
                    session_id=st.session_state["session_id"],
                    payload={
                        "action": "skip_qc",
                        "updated_resume": edited_resume.model_dump() if manual_changed else None,
                        "instructions": instructions,
                    },
                )
                st.session_state["pending_initial_draft_comments"] = []
                sync_state_to_db(result)
                st.session_state["active_page"] = "Human Approval"
                st.rerun()

            if not at_initial_interrupt:
                st.caption(
                    "Initial review routing is already complete. You can continue on **Optional Quality Check** or **Human Approval**."
                )

    with tabs[1]:
        st.markdown("### Complete Live Resume Preview")
        st.caption("Exactly how your clean resume content renders — zero comments, zero QC notes, zero logs.")
        render_resume_preview_html(edited_resume if not is_frozen else current_resume)

    with tabs[2]:
        st.markdown("### Draft Version History")
        versions = wf_state.get("draft_versions") or []
        if not versions:
            st.info("No versions saved yet.")
        else:
            for raw_v in reversed(versions):
                dv = DraftVersion.model_validate(raw_v)
                lock_icon = "🔒 " if dv.is_frozen else ""
                with st.expander(f"{lock_icon}{dv.version_label} — {dv.created_at[:19]}", expanded=False):
                    for n in dv.change_notes:
                        st.markdown(f"- {n}")
                    render_resume_preview_html(dv.resume_content)
