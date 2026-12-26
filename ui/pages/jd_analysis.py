"""Page 5: Agent 2 — Job Description Analysis View."""

from __future__ import annotations

import streamlit as st

from models.schemas import JobDescriptionAnalysis
from ui.components import get_wf_state, render_hero, render_keyword_chips


def render() -> None:
    render_hero(
        "Agent 2 • Target Role Breakdown",
        "Job Description Analysis",
        "Mandatory vs preferred skills, ATS keywords, qualifications, and requirements classified by importance.",
    )

    wf_state = get_wf_state()
    raw = wf_state.get("jd_analysis")
    if not raw:
        st.info("Job description analysis has not run yet. Start from **Resume Upload**.")
        return

    jd = JobDescriptionAnalysis.model_validate(raw)

    st.markdown(
        f"""
        <div class="rt-card">
            <div class="rt-card-title" style="font-size:1.15rem;">{jd.job_title or 'Target Role'}</div>
            <div class="rt-muted">
                {' • '.join(x for x in (jd.company, jd.seniority_level, jd.employment_type, jd.location_or_remote) if x) or 'General role specification'}
            </div>
            <div style="margin-top:0.5rem;font-size:0.9rem;color:#334155;">{jd.role_focus_summary}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if jd.experience_requirements or jd.min_years_experience is not None:
        st.info(
            f"**Experience Requirement:** {jd.experience_requirements or 'Not specified'} "
            f"(Parsed minimum: {jd.min_years_experience if jd.min_years_experience is not None else 'N/A'} years)"
        )

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Mandatory Skills")
        render_keyword_chips(jd.mandatory_skills, "missing")
        st.markdown("#### Technical Keywords")
        render_keyword_chips(jd.technical_keywords, "info")
    with c2:
        st.markdown("#### Preferred Skills")
        render_keyword_chips(jd.preferred_skills, "pref")
        st.markdown("#### ATS Keywords")
        render_keyword_chips(jd.ats_keywords, "match")

    tabs = st.tabs(["Classified Requirements", "Qualifications & Responsibilities", "Soft Skills", "Raw JSON"])

    with tabs[0]:
        if not jd.classified_requirements:
            st.caption("No classified requirements returned.")
        else:
            rows = [
                {
                    "Importance": r.importance.upper(),
                    "Category": r.category.replace("_", " ").title(),
                    "Requirement": r.requirement,
                }
                for r in jd.classified_requirements
            ]
            st.dataframe(rows, use_container_width=True, hide_index=True)

    with tabs[1]:
        qa, qb = st.columns(2)
        with qa:
            st.markdown("#### Required Qualifications")
            for q in jd.required_qualifications:
                st.markdown(f"- {q}")
            if jd.preferred_qualifications:
                st.markdown("#### Preferred Qualifications")
                for q in jd.preferred_qualifications:
                    st.markdown(f"- {q}")
        with qb:
            st.markdown("#### Core Responsibilities")
            for r in jd.responsibilities:
                st.markdown(f"- {r}")

    with tabs[2]:
        render_keyword_chips(jd.soft_skills, "match")

    with tabs[3]:
        st.json(jd.model_dump())
