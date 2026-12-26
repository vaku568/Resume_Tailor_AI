"""Resume Tailor Agentic AI System — Version 2.1

Main Streamlit application entrypoint with startup Gemini configuration check,
custom modern styling, persistent SQLite session handling, and 10-page routing.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    page_title="Resume Tailor Agentic AI v2.1",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

from ui.components import (
    get_settings,
    get_wf_state,
    init_session_state,
    reset_workflow_session,
)
from ui.pages import (
    ats_report,
    dashboard,
    downloads,
    execution_status,
    human_approval,
    jd_analysis,
    quality_check,
    resume_analysis,
    resume_editor,
    upload,
)
from ui.styles import CUSTOM_CSS

PAGES = {
    "Dashboard": dashboard.render,
    "Resume Upload": upload.render,
    "Agent Execution Status": execution_status.render,
    "Resume Analysis": resume_analysis.render,
    "Job Description Analysis": jd_analysis.render,
    "Resume Editor and Preview": resume_editor.render,
    "Optional Quality Check": quality_check.render,
    "Human Approval": human_approval.render,
    "ATS Evaluation Report": ats_report.render,
    "Final Downloads": downloads.render,
}


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    init_session_state()

    settings = get_settings()
    is_valid, startup_issues = settings.validate_startup()
    wf_state = get_wf_state()

    with st.sidebar:
        st.markdown("## Resume Tailor AI")
        st.caption("Version 2.1 • 5-Agent LangGraph")
        st.divider()

        page_names = list(PAGES.keys())
        current_page = st.session_state.get("active_page", "Dashboard")
        if current_page not in page_names:
            current_page = "Dashboard"

        selected = st.radio(
            "Navigation",
            options=page_names,
            index=page_names.index(current_page),
            label_visibility="collapsed",
        )
        if selected != current_page:
            st.session_state["active_page"] = selected
            st.rerun()

        st.divider()
        st.caption(f"Session: `{st.session_state['session_id']}`")
        if is_valid:
            st.success(f"Gemini Ready ({settings.gemini_model})")
        else:
            st.error("GEMINI_API_KEY Missing")

        if wf_state.get("is_approved"):
            apr_id = (wf_state.get("approval_record") or {}).get("approved_version_id", "")
            st.info(f"Approved & Frozen: {apr_id}")

        if st.button("Start New Session", use_container_width=True):
            reset_workflow_session()
            st.session_state["active_page"] = "Dashboard"
            st.rerun()

    # Global non-blocking startup configuration banner (never exposes key value!)
    if not is_valid:
        st.warning(
            "**Startup Configuration Required:** "
            + " ".join(startup_issues)
            + " Add your key directly to the local `.env` file (never paste secrets in chat)."
        )

    # Render selected page
    PAGES[st.session_state["active_page"]]()


if __name__ == "__main__":
    main()
