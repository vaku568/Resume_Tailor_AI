"""Page 4: Agent 1 — Resume Analysis View."""

from __future__ import annotations

import streamlit as st

from models.schemas import ResumeAnalysis
from ui.components import get_wf_state, render_hero, render_keyword_chips


def render() -> None:
    render_hero(
        "Agent 1 • Structured Candidate Profile",
        "Resume Analysis",
        "Structured JSON extraction of candidate facts, skills, experience, projects, structure, and missing details.",
    )

    wf_state = get_wf_state()
    raw = wf_state.get("resume_analysis")
    if not raw:
        st.info("Resume analysis has not run yet. Upload a resume and launch the pipeline on **Resume Upload**.")
        return

    analysis = ResumeAnalysis.model_validate(raw)
    info = analysis.candidate_info

    # Candidate header card
    st.markdown(
        f"""
        <div class="rt-card">
            <div class="rt-card-title" style="font-size:1.15rem;">{info.full_name or 'Name not detected'}</div>
            <div class="rt-muted">{info.headline or ''}</div>
            <div style="margin-top:0.4rem;font-size:0.86rem;color:#334155;">
                {' • '.join(x for x in (info.email, info.phone, info.location, info.linkedin, info.github) if x) or 'Contact details not found.'}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if analysis.professional_summary:
        st.markdown("### Extracted Professional Summary")
        st.write(analysis.professional_summary)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("#### Technical Skills")
        render_keyword_chips(analysis.technical_skills, "info")
    with c2:
        st.markdown("#### Tools & Frameworks")
        render_keyword_chips(analysis.tools_and_frameworks, "pref")
    with c3:
        st.markdown("#### Soft Skills")
        render_keyword_chips(analysis.soft_skills, "match")

    tabs = st.tabs(["Experience", "Projects", "Education & Certs", "Structure & Gaps", "Raw JSON"])

    with tabs[0]:
        if not analysis.experience:
            st.caption("No experience entries detected.")
        for exp in analysis.experience:
            with st.container(border=True):
                st.markdown(f"**{exp.role}** — {exp.company}")
                st.caption(f"{exp.start_date} – {exp.end_date} | {exp.location}")
                for b in exp.bullets:
                    st.markdown(f"- {b}")
                if exp.technologies:
                    render_keyword_chips(exp.technologies, "info")

    with tabs[1]:
        if not analysis.projects:
            st.caption("No project entries detected.")
        for proj in analysis.projects:
            with st.container(border=True):
                st.markdown(f"**{proj.name}** {f'({proj.role})' if proj.role else ''}")
                if proj.description:
                    st.write(proj.description)
                for b in proj.bullets:
                    st.markdown(f"- {b}")
                if proj.technologies:
                    render_keyword_chips(proj.technologies, "pref")

    with tabs[2]:
        st.markdown("#### Education")
        for edu in analysis.education:
            st.markdown(f"- **{edu.degree}** — {edu.institution} ({edu.start_date}–{edu.end_date}) {edu.gpa_or_honors}")
        st.markdown("#### Certifications")
        for cert in analysis.certifications:
            st.markdown(f"- **{cert.name}** — {cert.issuer} ({cert.date})")
        if analysis.achievements:
            st.markdown("#### Achievements")
            for a in analysis.achievements:
                st.markdown(f"- {a}")

    with tabs[3]:
        s = analysis.structure
        st.write(f"**Estimated Years of Experience:** {s.estimated_years_experience if s.estimated_years_experience is not None else 'Not determinable'}")
        st.write("**Detected Section Order:** " + ", ".join(s.section_order or s.detected_sections or ["None"]))
        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown("#### Strengths")
            for item in analysis.strengths:
                st.success(item)
            st.markdown("#### Missing Information")
            for item in analysis.missing_information:
                st.warning(item)
        with col_b:
            st.markdown("#### ATS Readiness Observations")
            for item in s.ats_readiness_observations:
                st.info(item)
            st.markdown("#### Improvement Opportunities")
            for item in analysis.improvement_opportunities:
                st.markdown(f"- {item}")

    with tabs[4]:
        st.json(analysis.model_dump())
