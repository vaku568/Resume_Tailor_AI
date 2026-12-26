"""Page 10: Final Approved DOCX & PDF Downloads."""

from __future__ import annotations

import streamlit as st

from models.schemas import ApprovalRecord, TailoredResume
from ui.components import (
    get_resume_artifacts,
    get_wf_state,
    render_hero,
    render_resume_preview_html,
)


def render() -> None:
    render_hero(
        "Step 5 • Clean Export Deliverables",
        "Final Downloads",
        "Download ATS-friendly DOCX and PDF files containing ONLY the approved, frozen resume content — zero comments, instructions, QC notes, or logs.",
    )

    wf_state = get_wf_state()
    if not wf_state.get("is_approved") or not wf_state.get("approved_resume"):
        st.warning(
            "🔒 Final downloads unlock after human approval and freeze on **Human Approval**."
        )
        return

    approval = ApprovalRecord.model_validate(wf_state["approval_record"])
    approved_resume = TailoredResume.model_validate(wf_state["approved_resume"])
    artifacts = get_resume_artifacts(approval.approved_version_id, approved_resume)

    meta = wf_state.get("generated_files") or {}
    safe_name = (approved_resume.candidate_info.full_name or "candidate").strip().replace(" ", "_")
    docx_name = meta.get("docx_filename") or f"{safe_name}_Tailored_Resume_{approval.approved_version_id}.docx"
    pdf_name = meta.get("pdf_filename") or f"{safe_name}_Tailored_Resume_{approval.approved_version_id}.pdf"

    st.markdown(
        f"""
        <div class="frozen-banner">
            <strong>Approved Version Ready for Download:</strong> <code>{approval.approved_version_id}</code><br>
            Frozen at <code>{approval.approved_at}</code> &bull;
            Content integrity hash: <code>{approval.content_sha256[:20]}...</code>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            f"""
            <div class="rt-card">
                <div class="rt-card-title">ATS-Friendly DOCX</div>
                <div class="rt-muted">Single-column Word document formatted for maximum ATS parsing accuracy ({len(artifacts['docx']):,} bytes).</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.download_button(
            label="⬇ Download Approved DOCX",
            data=artifacts["docx"],
            file_name=docx_name,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="primary",
            use_container_width=True,
        )

    with c2:
        st.markdown(
            f"""
            <div class="rt-card">
                <div class="rt-card-title">ATS-Friendly PDF</div>
                <div class="rt-muted">Clean, selectable-text PDF generated with ReportLab ({len(artifacts['pdf']):,} bytes).</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.download_button(
            label="⬇ Download Approved PDF",
            data=artifacts["pdf"],
            file_name=pdf_name,
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )

    st.markdown(
        '<div class="isolation-note"><strong>Clean Export Verification:</strong> '
        'Only <code>TailoredResume</code> fields (contact header, summary, skills, experience, projects, education, certifications, achievements, languages) '
        'are passed into the DOCX and PDF generators. Comments, instructions, QC reports, approval notes, and logs are excluded by design.</div>',
        unsafe_allow_html=True,
    )

    with st.expander("Preview Exact Approved Content", expanded=False):
        render_resume_preview_html(approved_resume)
