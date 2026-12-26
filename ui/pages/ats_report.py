"""Page 9: Agent 5 — Advanced ATS Evaluation Report."""

from __future__ import annotations

import streamlit as st

from models.schemas import FinalATSReport
from ui.components import get_wf_state, render_hero, render_keyword_chips


def render() -> None:
    render_hero(
        "Agent 5 • Post-Approval Compatibility Report",
        "ATS Evaluation Report",
        "Clearly separated results from the custom Python ATS engine, optional external ATS APIs, and optional Gemini qualitative assessment.",
    )

    wf_state = get_wf_state()
    if not wf_state.get("is_approved"):
        st.warning(
            "🔒 ATS evaluation is strictly locked until you approve and freeze the resume on **Human Approval**."
        )
        return

    raw_report = wf_state.get("ats_report")
    if not raw_report:
        st.info("No ATS report found yet. Complete approval on **Human Approval** to trigger Agent 5.")
        return

    report = FinalATSReport.model_validate(raw_report)
    custom = report.custom_ats

    st.markdown(
        f'<div class="disclaimer-box"><strong>Transparency Notice:</strong> {custom.disclaimer}</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"Approved Version ID: `{report.approved_version_id}` • Evaluated At: `{report.evaluated_at}` • "
        f"Sources: {', '.join(report.evaluation_sources)}"
    )

    # Custom Python ATS Scores
    st.markdown("### 1. Custom Python ATS Engine (Estimated)")
    s1, s2, s3, s4 = st.columns(4)
    s1.markdown(
        f'<div class="score-card"><div class="score-value">{custom.overall_score:.1f}%</div>'
        f'<div class="score-label">Overall Estimated Score</div></div>',
        unsafe_allow_html=True,
    )
    s2.markdown(
        f'<div class="score-card"><div class="score-value">{custom.keyword_coverage_score:.1f}%</div>'
        f'<div class="score-label">Keyword Coverage</div></div>',
        unsafe_allow_html=True,
    )
    s3.markdown(
        f'<div class="score-card"><div class="score-value">{custom.skills_match_score:.1f}%</div>'
        f'<div class="score-label">Skills Match</div></div>',
        unsafe_allow_html=True,
    )
    s4.markdown(
        f'<div class="score-card"><div class="score-value">{custom.formatting_compatibility_score:.1f}%</div>'
        f'<div class="score-label">Formatting Score</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown("#### Dimension Breakdown")
    dims = [
        ("Keyword Coverage (25% weight)", custom.keyword_coverage_score),
        ("Skills Match (30% weight)", custom.skills_match_score),
        ("Experience Relevance (20% weight)", custom.experience_relevance_score),
        ("Qualification Match (10% weight)", custom.qualification_match_score),
        ("Section Structure (8% weight)", custom.section_structure_score),
        ("Formatting Compatibility (7% weight)", custom.formatting_compatibility_score),
    ]
    for label, val in dims:
        st.write(f"**{label}** — `{val:.1f}%`")
        st.progress(max(0.0, min(1.0, val / 100.0)))

    st.markdown("#### Keywords & Skills Match")
    k1, k2 = st.columns(2)
    with k1:
        st.markdown("**Matched Keywords**")
        render_keyword_chips(custom.matched_keywords, "match")
        st.markdown("**Matched Mandatory Skills**")
        render_keyword_chips(custom.matched_mandatory_skills, "match")
        if custom.matched_preferred_skills:
            st.markdown("**Matched Preferred Skills**")
            render_keyword_chips(custom.matched_preferred_skills, "pref")
    with k2:
        st.markdown("**Missing Keywords**")
        render_keyword_chips(custom.missing_keywords, "missing")
        st.markdown("**Missing Mandatory Skills**")
        render_keyword_chips(custom.missing_mandatory_skills, "missing")
        if custom.missing_preferred_skills:
            st.markdown("**Missing Preferred Skills**")
            render_keyword_chips(custom.missing_preferred_skills, "info")

    c_chk, c_sug = st.columns(2)
    with c_chk:
        st.markdown("#### Formatting Compatibility Checks")
        for check, passed in custom.formatting_checks.items():
            st.markdown(f"{'✅' if passed else '⚠️'} {check}")
    with c_sug:
        st.markdown("#### Improvement Suggestions")
        for sug in custom.improvement_suggestions:
            st.info(sug)

    # 2. Optional External ATS Adapters
    st.markdown("---")
    st.markdown("### 2. External ATS API Adapters (Optional)")
    if not report.external_ats_results:
        st.caption("External ATS adapters were not executed for this evaluation.")
    else:
        for ext in report.external_ats_results:
            with st.container(border=True):
                status_tag = (
                    "Completed"
                    if ext.executed and ext.success
                    else ("Failed" if ext.executed and not ext.success else "Not Configured / Optional")
                )
                st.markdown(f"**{ext.provider}** — `{status_tag}`")
                st.write(ext.summary)
                if ext.estimated_score is not None:
                    st.metric(f"{ext.provider} Score / Confidence", f"{ext.estimated_score:.1f}%")
                if ext.raw_highlights:
                    st.json(ext.raw_highlights)
                if ext.error:
                    st.warning(ext.error)

    # 3. Optional Gemini Qualitative Assessment
    st.markdown("---")
    st.markdown("### 3. Gemini Qualitative Assessment (Optional)")
    if report.gemini_assessment:
        ga = report.gemini_assessment
        st.caption(ga.disclaimer)
        st.metric("Qualitative AI Alignment Score", f"{ga.qualitative_score}/100")
        st.write(ga.alignment_summary)
        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Strongest Matches**")
            for item in ga.strongest_matches:
                st.success(item)
        with g2:
            st.markdown("**Remaining Gaps**")
            for item in ga.remaining_gaps:
                st.warning(item)
        if ga.actionable_recommendations:
            st.markdown("**Actionable Recommendations**")
            for rec in ga.actionable_recommendations:
                st.markdown(f"- {rec}")
    elif report.gemini_assessment_error:
        st.warning(report.gemini_assessment_error)
    else:
        st.caption("Optional Gemini qualitative assessment was not requested during approval.")
