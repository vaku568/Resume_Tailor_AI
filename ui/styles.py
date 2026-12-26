"""Custom modern CSS styling for the Resume Tailor Agentic AI System v2.1."""

CUSTOM_CSS = """
<style>
    /* Global layout polish */
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        max-width: 1220px;
    }

    /* Sidebar branding */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0F172A 0%, #1E293B 100%);
        color: #F8FAFC;
    }
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] span,
    [data-testid="stSidebar"] div {
        color: #E2E8F0;
    }
    [data-testid="stSidebar"] .stRadio > div > label {
        background: rgba(255, 255, 255, 0.04);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 8px;
        padding: 0.42rem 0.65rem;
        margin-bottom: 0.25rem;
        transition: all 0.15s ease;
    }
    [data-testid="stSidebar"] .stRadio > div > label:hover {
        background: rgba(59, 130, 246, 0.22);
        border-color: rgba(96, 165, 250, 0.5);
    }

    /* Hero header card */
    .hero-banner {
        background: linear-gradient(125deg, #0F172A 0%, #1E3A8A 62%, #1D4ED8 100%);
        color: #FFFFFF;
        border-radius: 14px;
        padding: 1.5rem 1.75rem;
        margin-bottom: 1.25rem;
        box-shadow: 0 10px 25px -10px rgba(15, 23, 42, 0.35);
    }
    .hero-banner h1 {
        color: #FFFFFF;
        font-size: 1.65rem;
        font-weight: 700;
        margin: 0 0 0.35rem 0;
        letter-spacing: -0.02em;
    }
    .hero-banner p {
        color: #DBEAFE;
        font-size: 0.95rem;
        margin: 0;
    }
    .hero-badge {
        display: inline-block;
        background: rgba(255, 255, 255, 0.16);
        color: #F8FAFC;
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        margin-bottom: 0.55rem;
    }

    /* Surface cards */
    .rt-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1.05rem 1.2rem;
        margin-bottom: 0.9rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    }
    .rt-card-title {
        font-size: 0.96rem;
        font-weight: 700;
        color: #0F172A;
        margin-bottom: 0.35rem;
    }
    .rt-muted {
        color: #64748B;
        font-size: 0.86rem;
    }

    /* Status badges */
    .status-pill {
        display: inline-block;
        font-size: 0.74rem;
        font-weight: 700;
        padding: 0.18rem 0.62rem;
        border-radius: 999px;
        letter-spacing: 0.02em;
        white-space: nowrap;
    }
    .status-completed { background: #DCFCE7; color: #166534; border: 1px solid #BBF7D0; }
    .status-running   { background: #DBEAFE; color: #1E40AF; border: 1px solid #BFDBFE; }
    .status-pending   { background: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; }
    .status-failed    { background: #FEE2E2; color: #991B1B; border: 1px solid #FECACA; }
    .status-skipped   { background: #FEF3C7; color: #92400E; border: 1px solid #FDE68A; }

    /* Keyword tags */
    .kw-chip {
        display: inline-block;
        padding: 0.2rem 0.58rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin: 0.14rem 0.22rem 0.14rem 0;
    }
    .kw-match   { background: #DCFCE7; color: #166534; border: 1px solid #86EFAC; }
    .kw-missing { background: #FEE2E2; color: #991B1B; border: 1px solid #FCA5A5; }
    .kw-info    { background: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; }
    .kw-pref    { background: #F5F3FF; color: #5B21B6; border: 1px solid #DDD6FE; }

    /* Paper-like Resume Preview Sheet */
    .resume-sheet {
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 8px;
        padding: 2rem 2.2rem;
        box-shadow: 0 6px 20px rgba(15, 23, 42, 0.08);
        color: #1E293B;
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
        line-height: 1.48;
    }
    .resume-sheet-header {
        text-align: center;
        border-bottom: 2px solid #1E3A8A;
        padding-bottom: 0.75rem;
        margin-bottom: 1rem;
    }
    .resume-sheet-name {
        font-size: 1.55rem;
        font-weight: 800;
        color: #0F172A;
        margin: 0;
    }
    .resume-sheet-headline {
        font-size: 0.96rem;
        color: #334155;
        margin: 0.18rem 0;
    }
    .resume-sheet-contact {
        font-size: 0.84rem;
        color: #475569;
    }
    .resume-sec-heading {
        font-size: 0.9rem;
        font-weight: 800;
        color: #1E3A8A;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        border-bottom: 1px solid #CBD5E1;
        padding-bottom: 0.18rem;
        margin: 1rem 0 0.45rem 0;
    }
    .resume-item-title {
        font-weight: 700;
        font-size: 0.94rem;
        color: #0F172A;
        margin-top: 0.5rem;
    }
    .resume-item-meta {
        font-size: 0.82rem;
        color: #64748B;
        font-style: italic;
        margin-bottom: 0.25rem;
    }
    .resume-sheet ul {
        margin: 0.2rem 0 0.45rem 1.2rem;
        padding: 0;
    }
    .resume-sheet li {
        font-size: 0.89rem;
        margin-bottom: 0.22rem;
    }

    /* Pipeline stepper */
    .stepper-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-bottom: 1rem;
    }
    .step-box {
        flex: 1 1 110px;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 9px;
        padding: 0.48rem 0.55rem;
        text-align: center;
        font-size: 0.74rem;
        font-weight: 600;
        color: #475569;
    }
    .step-done    { background: #F0FDF4; border-color: #86EFAC; color: #166534; }
    .step-active  { background: #EFF6FF; border-color: #60A5FA; color: #1E40AF; box-shadow: 0 0 0 2px rgba(59,130,246,0.15); }
    .step-failed  { background: #FEF2F2; border-color: #FCA5A5; color: #991B1B; }
    .step-skipped { background: #FFFBEB; border-color: #FCD34D; color: #92400E; }

    /* Score highlight boxes */
    .score-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 0.9rem 1rem;
        text-align: center;
    }
    .score-value {
        font-size: 1.75rem;
        font-weight: 800;
        color: #1E3A8A;
        line-height: 1.1;
    }
    .score-label {
        font-size: 0.78rem;
        color: #64748B;
        font-weight: 600;
        margin-top: 0.25rem;
    }

    /* Callout boxes */
    .isolation-note {
        background: #EFF6FF;
        border-left: 4px solid #1E40AF;
        padding: 0.65rem 0.9rem;
        border-radius: 0 8px 8px 0;
        font-size: 0.85rem;
        color: #1E3A8A;
        margin-bottom: 0.8rem;
    }
    .frozen-banner {
        background: #ECFDF5;
        border: 1px solid #6EE7B7;
        border-left: 5px solid #059669;
        padding: 0.8rem 1rem;
        border-radius: 8px;
        color: #065F46;
        font-size: 0.9rem;
        margin-bottom: 1rem;
    }
    .disclaimer-box {
        background: #FFFBEB;
        border: 1px solid #FDE68A;
        border-left: 4px solid #D97706;
        padding: 0.65rem 0.9rem;
        border-radius: 0 8px 8px 0;
        font-size: 0.84rem;
        color: #92400E;
        margin-bottom: 0.9rem;
    }
</style>
"""
