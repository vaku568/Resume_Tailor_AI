"""Page 2: Resume Upload & Job Description Input."""

from __future__ import annotations

import hashlib
import socket
import streamlit as st

from models.schemas import AgentStatus
from services.document_parser import DocumentValidationError, parse_resume_bytes, validate_job_description
from ui.components import (
    get_db_service,
    get_settings,
    get_wf_state,
    get_workflow_engine,
    render_hero,
    sync_state_to_db,
)


def _detect_lan_ip() -> str:
    try:
        candidates = sorted({info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
        for ip in candidates:
            if not ip.startswith("127."):
                return ip
    except Exception:
        pass
    return "<your-laptop-ip>"


def _format_failed_agents(wf_state: dict) -> list[dict]:
    statuses = wf_state.get("agent_statuses") or {}
    failed = []
    for key in ("agent_1_resume_analyzer", "agent_2_job_analyzer", "agent_3_resume_tailor"):
        info = statuses.get(key) or {}
        if info.get("status") == AgentStatus.FAILED.value:
            failed.append(info)
    return failed


def render() -> None:
    render_hero(
        "Step 1 • Ingestion & Pipeline Launch",
        "Resume Upload & Target Job Description",
        "Upload a genuine PDF or DOCX resume and provide the target job description to launch Agents 1, 2, and 3.",
    )

    settings = get_settings()
    is_valid, issues = settings.validate_startup()
    if not is_valid:
        st.error(
            "Gemini API is not configured. Please add `GEMINI_API_KEY` to your local `.env` file "
            "(do not paste it in chat) before running the AI agents."
        )
        for issue in issues:
            st.caption(f"• {issue}")

    wf_state = get_wf_state()
    if wf_state.get("is_approved"):
        st.warning(
            "The current session is already approved and frozen. "
            "Use **New Session** in the sidebar to tailor a new resume."
        )

    # Show actionable recovery banner if an agent failed (preserving completed work!)
    failed_agents = _format_failed_agents(wf_state)
    if failed_agents and wf_state.get("parsed_document") and not wf_state.get("is_approved"):
        with st.container(border=True):
            st.error(
                "**Failed Agent(s):** "
                + ", ".join(a.get("display_name", a.get("agent_id", "")) for a in failed_agents)
            )
            for fa in failed_agents:
                st.write(f"- **{fa.get('display_name')}**: {fa.get('error') or wf_state.get('error_message')}")
            preserved = []
            if wf_state.get("resume_analysis"):
                preserved.append("Agent 1 — Resume Analyzer")
            if wf_state.get("jd_analysis"):
                preserved.append("Agent 2 — Job Description Analyzer")
            if preserved:
                st.success("**Preserved Completed Output(s):** " + ", ".join(preserved))
            if st.button(
                "Retry Failed Agent(s) Only (Sequential — Preserves Completed Outputs)",
                type="primary",
                key="retry_failed_upload_btn",
                use_container_width=True,
            ):
                session_id = st.session_state["session_id"]
                wf = get_workflow_engine()
                with st.status("Retrying failed agent(s) sequentially...", expanded=True) as retry_box:
                    result = wf.retry_failed_agents(session_id=session_id, current_state=wf_state)
                    sync_state_to_db(result)
                    if result.get("has_failure"):
                        retry_box.update(
                            label=f"Retry failed: {result.get('error_message')}",
                            state="error",
                        )
                        st.error(result.get("error_message"))
                    else:
                        retry_box.update(
                            label="All analysis agents and Agent 3 completed! Ready for Initial Resume Review.",
                            state="complete",
                        )
                        st.success("Tailored draft v1 is ready! Open **Resume Editor and Preview**.")
                        st.rerun()

    col1, col2 = st.columns([1, 1])

    with col1:
        st.markdown("### 1. Upload Candidate Resume")
        uploaded = st.file_uploader(
            f"Upload PDF or DOCX (max {settings.max_upload_size_mb} MB)",
            type=["pdf", "docx"],
            help="Scanned image-only PDFs cannot be parsed without text layers. Please upload a text-based PDF or DOCX.",
            disabled=bool(wf_state.get("is_approved")),
        )
        if uploaded is not None:
            st.caption(f"Selected: `{uploaded.name}` ({uploaded.size / 1024:.1f} KB)")

    with col2:
        st.markdown("### 2. Target Job Description")
        jd_text = st.text_area(
            "Paste the complete job description",
            height=220,
            value=wf_state.get("job_description_input", ""),
            placeholder="Paste job title, required qualifications, mandatory & preferred skills, responsibilities...",
            disabled=bool(wf_state.get("is_approved")),
        )
        st.caption(f"Character count: {len(jd_text):,}")

    # Execution mode control
    mode_options = ["parallel", "sequential"]
    default_idx = 0 if settings.analysis_execution_mode == "parallel" else 1
    exec_mode = st.radio(
        "Agent 1 & Agent 2 Execution Mode",
        options=mode_options,
        index=default_idx,
        format_func=lambda m: (
            "Parallel (Controlled concurrency + automatic Sequential fallback on 503/network error)"
            if m == "parallel"
            else "Sequential (One agent at a time — safest for unstable Wi-Fi or high-demand spikes)"
        ),
        horizontal=True,
        disabled=bool(wf_state.get("is_approved")),
    )

    with st.expander("Phone / Same Wi-Fi Access URL", expanded=False):
        lan_ip = _detect_lan_ip()
        st.write(
            f"To open this app from your phone on the **same Wi-Fi / hotspot**, do **not** use `localhost`. "
            f"Open: **`http://{lan_ip}:8501`** (ensure Windows Firewall allows TCP port 8501)."
        )

    # Show already parsed summary if available
    if wf_state.get("parsed_document"):
        pd_info = wf_state["parsed_document"]
        with st.expander(f"Currently Parsed Resume: {pd_info['filename']}", expanded=False):
            st.write(
                f"**Type:** `{pd_info['file_type'].upper()}` | "
                f"**Pages:** {pd_info['page_count']} | "
                f"**Words:** {pd_info['word_count']} | "
                f"**Sections:** {', '.join(pd_info.get('detected_sections') or ['None detected'])}"
            )
            for w in pd_info.get("warnings") or []:
                st.warning(w)
            st.text_area("Extracted Text Preview", value=pd_info.get("raw_text", ""), height=200, disabled=True)

    st.markdown("---")
    run_disabled = bool(wf_state.get("is_approved")) or not is_valid
    if st.button("Process & Run Agents 1, 2, and 3", type="primary", disabled=run_disabled, use_container_width=True):
        if uploaded is None:
            st.error("Please upload a PDF or DOCX resume file first.")
            return
        try:
            file_bytes = uploaded.getvalue()
            parsed_doc = parse_resume_bytes(
                uploaded.name,
                file_bytes,
                max_size_bytes=settings.max_upload_size_bytes,
            )
            clean_jd = validate_job_description(jd_text)
        except DocumentValidationError as exc:
            st.error(str(exc))
            return

        # Duplicate request prevention via content hash lock
        session_id = st.session_state["session_id"]
        req_key = hashlib.sha256(
            f"{session_id}:{parsed_doc.filename}:{len(file_bytes)}:{clean_jd[:200]}".encode()
        ).hexdigest()[:24]
        db = get_db_service()
        if not db.acquire_request_lock(session_id, req_key):
            st.warning("This exact request is already running. Please wait for completion.")
            return

        try:
            mode_label = "sequentially" if exec_mode == "sequential" else "in parallel (with sequential fallback)"
            with st.status(
                f"Executing LangGraph workflow (Document Processing → Agent 1 & Agent 2 {mode_label} → Agent 3)...",
                expanded=True,
            ) as status_box:
                st.write(
                    f"Parsed **{parsed_doc.filename}** ({parsed_doc.word_count} words, {parsed_doc.page_count} page(s))."
                )
                for warn in parsed_doc.warnings:
                    st.warning(warn)

                st.write(
                    f"Running **Agent 1 (Resume Analyzer)** and **Agent 2 (Job Description Analyzer)** {mode_label}, "
                    "then **Agent 3 (Resume Tailoring)**..."
                )
                wf = get_workflow_engine()
                result = wf.start(
                    session_id=session_id,
                    parsed_document=parsed_doc,
                    job_description_text=clean_jd,
                    max_revisions=settings.max_revisions,
                    execution_mode=exec_mode,
                    auto_fallback=True,
                )
                sync_state_to_db(result)

                if result.get("has_failure"):
                    now_failed = _format_failed_agents(result)
                    failed_names = (
                        ", ".join(a.get("display_name", "") for a in now_failed)
                        if now_failed
                        else "Workflow Step"
                    )
                    detail = result.get("error_message") or "Unknown error during execution."
                    status_box.update(label=f"{failed_names} failed.", state="error")
                    st.error(f"**{failed_names} failed:** {detail}")
                    st.info(
                        "Any completed agent outputs were preserved. Click **Retry Failed Agent(s) Only** above "
                        "or on **Agent Execution Status** to continue without restarting."
                    )
                else:
                    if result.get("fallback_used"):
                        st.info(
                            "Note: Parallel execution hit a temporary connection error, so the system automatically "
                            "switched to Sequential mode and completed successfully."
                        )
                    status_box.update(
                        label="Agents 1, 2, and 3 completed! Ready for Initial Resume Review.",
                        state="complete",
                    )
                    st.success(
                        "Tailored draft v1 is ready! Open **Resume Editor and Preview** to inspect, edit, add comments, or run optional QC."
                    )
        except Exception as exc:
            st.error(f"Unexpected execution error ({type(exc).__name__}): {exc}")
        finally:
            db.release_request_lock(req_key, status="done")
