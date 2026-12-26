"""ATS-friendly DOCX and PDF resume exporters.

STRICT ISOLATION GUARANTEE:
Generators accept ONLY a `TailoredResume` instance.
User comments, internal instructions, QC notes, approval notes, and agent logs
are structurally excluded from every generated file.
"""

from __future__ import annotations

import io
from typing import List
from xml.sax.saxutils import escape

from models.schemas import TailoredResume

DEFAULT_SECTION_ORDER = [
    "Summary",
    "Skills",
    "Experience",
    "Projects",
    "Education",
    "Certifications",
    "Achievements",
]


def _ordered_sections(resume: TailoredResume) -> List[str]:
    ordered: List[str] = []
    for name in list(resume.section_order) + DEFAULT_SECTION_ORDER:
        if name in DEFAULT_SECTION_ORDER and name not in ordered:
            ordered.append(name)
    return ordered


def _contact_line(resume: TailoredResume) -> str:
    info = resume.candidate_info
    parts = [p.strip() for p in (info.email, info.phone, info.location, info.linkedin, info.github, info.portfolio) if p and p.strip()]
    return " | ".join(parts)


def generate_docx_bytes(resume: TailoredResume) -> bytes:
    """Generate a clean, single-column ATS-friendly DOCX from pure approved resume content."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.6)
        section.bottom_margin = Inches(0.6)
        section.left_margin = Inches(0.65)
        section.right_margin = Inches(0.65)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    def add_bottom_border(paragraph, color_hex: str = "1E40AF") -> None:
        p_pr = paragraph._p.get_or_add_pPr()
        p_bdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:space"), "2")
        bottom.set(qn("w:color"), color_hex)
        p_bdr.append(bottom)
        p_pr.append(p_bdr)

    def add_section_heading(title: str) -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(title.upper())
        run.bold = True
        run.font.size = Pt(11)
        run.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)
        add_bottom_border(p)

    # Header (single-column for maximum ATS compatibility)
    info = resume.candidate_info
    if info.full_name.strip():
        name_p = doc.add_paragraph()
        name_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        name_p.paragraph_format.space_after = Pt(2)
        run = name_p.add_run(info.full_name.strip())
        run.bold = True
        run.font.size = Pt(18)
        run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    if info.headline.strip():
        hl_p = doc.add_paragraph()
        hl_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hl_p.paragraph_format.space_after = Pt(2)
        run = hl_p.add_run(info.headline.strip())
        run.font.size = Pt(10.5)
        run.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

    contact = _contact_line(resume)
    if contact:
        c_p = doc.add_paragraph()
        c_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        c_p.paragraph_format.space_after = Pt(8)
        run = c_p.add_run(contact)
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    for sec in _ordered_sections(resume):
        if sec == "Summary" and resume.professional_summary.strip():
            add_section_heading("Professional Summary")
            p = doc.add_paragraph(resume.professional_summary.strip())
            p.paragraph_format.space_after = Pt(4)

        elif sec == "Skills" and (resume.technical_skills or resume.soft_skills):
            add_section_heading("Skills")
            if resume.technical_skills:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(2)
                lbl = p.add_run("Technical Skills: ")
                lbl.bold = True
                p.add_run(", ".join(resume.technical_skills))
            if resume.soft_skills:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(4)
                lbl = p.add_run("Soft Skills: ")
                lbl.bold = True
                p.add_run(", ".join(resume.soft_skills))

        elif sec == "Experience" and resume.experience:
            add_section_heading("Experience")
            for exp in resume.experience:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.keep_with_next = True
                role_company = " | ".join(x for x in (exp.role.strip(), exp.company.strip()) if x)
                r = p.add_run(role_company)
                r.bold = True
                r.font.size = Pt(10.5)
                date_loc = " | ".join(
                    x
                    for x in (
                        f"{exp.start_date.strip()} – {exp.end_date.strip()}".strip(" –"),
                        exp.location.strip(),
                    )
                    if x
                )
                if date_loc:
                    mp = doc.add_paragraph()
                    mp.paragraph_format.space_after = Pt(2)
                    mp.paragraph_format.keep_with_next = True
                    mr = mp.add_run(date_loc)
                    mr.italic = True
                    mr.font.size = Pt(9.5)
                    mr.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
                for b in exp.bullets:
                    if b.strip():
                        bp = doc.add_paragraph(b.strip(), style="List Bullet")
                        bp.paragraph_format.space_after = Pt(1.5)
                        bp.paragraph_format.space_before = Pt(0)
                if exp.technologies:
                    tp = doc.add_paragraph()
                    tp.paragraph_format.space_after = Pt(3)
                    tl = tp.add_run("Technologies: ")
                    tl.bold = True
                    tl.font.size = Pt(9.5)
                    tv = tp.add_run(", ".join(exp.technologies))
                    tv.font.size = Pt(9.5)

        elif sec == "Projects" and resume.projects:
            add_section_heading("Projects")
            for proj in resume.projects:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.keep_with_next = True
                header = " | ".join(x for x in (proj.name.strip(), proj.role.strip(), proj.date.strip()) if x)
                r = p.add_run(header)
                r.bold = True
                if proj.link.strip():
                    lp = doc.add_paragraph()
                    lp.paragraph_format.space_after = Pt(1)
                    lr = lp.add_run(proj.link.strip())
                    lr.font.size = Pt(9)
                    lr.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
                if proj.description.strip():
                    dp = doc.add_paragraph(proj.description.strip())
                    dp.paragraph_format.space_after = Pt(1.5)
                for b in proj.bullets:
                    if b.strip():
                        bp = doc.add_paragraph(b.strip(), style="List Bullet")
                        bp.paragraph_format.space_after = Pt(1.5)
                if proj.technologies:
                    tp = doc.add_paragraph()
                    tp.paragraph_format.space_after = Pt(3)
                    tl = tp.add_run("Technologies: ")
                    tl.bold = True
                    tl.font.size = Pt(9.5)
                    tv = tp.add_run(", ".join(proj.technologies))
                    tv.font.size = Pt(9.5)

        elif sec == "Education" and resume.education:
            add_section_heading("Education")
            for edu in resume.education:
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(3)
                p.paragraph_format.space_after = Pt(1)
                header = " | ".join(x for x in (edu.degree.strip(), edu.institution.strip()) if x)
                r = p.add_run(header)
                r.bold = True
                meta = " | ".join(
                    x
                    for x in (
                        f"{edu.start_date.strip()} – {edu.end_date.strip()}".strip(" –"),
                        edu.location.strip(),
                        edu.gpa_or_honors.strip(),
                    )
                    if x
                )
                if meta:
                    mp = doc.add_paragraph()
                    mp.paragraph_format.space_after = Pt(1.5)
                    mr = mp.add_run(meta)
                    mr.italic = True
                    mr.font.size = Pt(9.5)
                    mr.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
                if edu.coursework:
                    cp = doc.add_paragraph()
                    cp.paragraph_format.space_after = Pt(2)
                    cl = cp.add_run("Relevant Coursework: ")
                    cl.bold = True
                    cl.font.size = Pt(9.5)
                    cv = cp.add_run(", ".join(edu.coursework))
                    cv.font.size = Pt(9.5)

        elif sec == "Certifications" and resume.certifications:
            add_section_heading("Certifications")
            for cert in resume.certifications:
                parts = [x.strip() for x in (cert.name, cert.issuer, cert.date, cert.credential_id) if x and x.strip()]
                if parts:
                    bp = doc.add_paragraph(" | ".join(parts), style="List Bullet")
                    bp.paragraph_format.space_after = Pt(1.5)

        elif sec == "Achievements" and resume.achievements:
            add_section_heading("Achievements")
            for item in resume.achievements:
                if item.strip():
                    bp = doc.add_paragraph(item.strip(), style="List Bullet")
                    bp.paragraph_format.space_after = Pt(1.5)

    if resume.languages:
        add_section_heading("Languages")
        doc.add_paragraph(", ".join(resume.languages))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def generate_pdf_bytes(resume: TailoredResume) -> bytes:
    """Generate a clean, single-column ATS-friendly PDF using ReportLab."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title=resume.candidate_info.full_name or "Resume",
    )

    styles = getSampleStyleSheet()
    name_style = ParagraphStyle(
        "ResumeName",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=21,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=2,
    )
    headline_style = ParagraphStyle(
        "ResumeHeadline",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=13,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#334155"),
        spaceAfter=2,
    )
    contact_style = ParagraphStyle(
        "ResumeContact",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8,
    )
    section_style = ParagraphStyle(
        "SectionTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=9,
        spaceAfter=2,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=2.5,
    )
    item_title_style = ParagraphStyle(
        "ItemTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.8,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=4,
        spaceAfter=1,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.8,
        leading=11.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=2,
    )
    bullet_style = ParagraphStyle(
        "BulletItem",
        parent=body_style,
        leftIndent=14,
        firstLineIndent=-8,
        spaceAfter=1.8,
    )

    story = []

    def add_heading(title: str) -> None:
        story.append(Paragraph(escape(title.upper()), section_style))
        story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#1E40AF"), spaceAfter=4))

    info = resume.candidate_info
    if info.full_name.strip():
        story.append(Paragraph(escape(info.full_name.strip()), name_style))
    if info.headline.strip():
        story.append(Paragraph(escape(info.headline.strip()), headline_style))
    contact = _contact_line(resume)
    if contact:
        story.append(Paragraph(escape(contact), contact_style))

    for sec in _ordered_sections(resume):
        if sec == "Summary" and resume.professional_summary.strip():
            add_heading("Professional Summary")
            story.append(Paragraph(escape(resume.professional_summary.strip()), body_style))

        elif sec == "Skills" and (resume.technical_skills or resume.soft_skills):
            add_heading("Skills")
            if resume.technical_skills:
                story.append(
                    Paragraph(
                        f"<b>Technical Skills:</b> {escape(', '.join(resume.technical_skills))}",
                        body_style,
                    )
                )
            if resume.soft_skills:
                story.append(
                    Paragraph(
                        f"<b>Soft Skills:</b> {escape(', '.join(resume.soft_skills))}",
                        body_style,
                    )
                )

        elif sec == "Experience" and resume.experience:
            add_heading("Experience")
            for exp in resume.experience:
                title = " | ".join(x for x in (exp.role.strip(), exp.company.strip()) if x)
                if title:
                    story.append(Paragraph(escape(title), item_title_style))
                meta = " | ".join(
                    x
                    for x in (
                        f"{exp.start_date.strip()} - {exp.end_date.strip()}".strip(" -"),
                        exp.location.strip(),
                    )
                    if x
                )
                if meta:
                    story.append(Paragraph(escape(meta), meta_style))
                for b in exp.bullets:
                    if b.strip():
                        story.append(Paragraph(f"- {escape(b.strip())}", bullet_style))
                if exp.technologies:
                    story.append(
                        Paragraph(
                            f"<b>Technologies:</b> {escape(', '.join(exp.technologies))}",
                            body_style,
                        )
                    )

        elif sec == "Projects" and resume.projects:
            add_heading("Projects")
            for proj in resume.projects:
                header = " | ".join(x for x in (proj.name.strip(), proj.role.strip(), proj.date.strip()) if x)
                if header:
                    story.append(Paragraph(escape(header), item_title_style))
                if proj.link.strip():
                    story.append(Paragraph(escape(proj.link.strip()), meta_style))
                if proj.description.strip():
                    story.append(Paragraph(escape(proj.description.strip()), body_style))
                for b in proj.bullets:
                    if b.strip():
                        story.append(Paragraph(f"- {escape(b.strip())}", bullet_style))
                if proj.technologies:
                    story.append(
                        Paragraph(
                            f"<b>Technologies:</b> {escape(', '.join(proj.technologies))}",
                            body_style,
                        )
                    )

        elif sec == "Education" and resume.education:
            add_heading("Education")
            for edu in resume.education:
                header = " | ".join(x for x in (edu.degree.strip(), edu.institution.strip()) if x)
                if header:
                    story.append(Paragraph(escape(header), item_title_style))
                meta = " | ".join(
                    x
                    for x in (
                        f"{edu.start_date.strip()} - {edu.end_date.strip()}".strip(" -"),
                        edu.location.strip(),
                        edu.gpa_or_honors.strip(),
                    )
                    if x
                )
                if meta:
                    story.append(Paragraph(escape(meta), meta_style))
                if edu.coursework:
                    story.append(
                        Paragraph(
                            f"<b>Relevant Coursework:</b> {escape(', '.join(edu.coursework))}",
                            body_style,
                        )
                    )

        elif sec == "Certifications" and resume.certifications:
            add_heading("Certifications")
            for cert in resume.certifications:
                parts = [x.strip() for x in (cert.name, cert.issuer, cert.date, cert.credential_id) if x and x.strip()]
                if parts:
                    story.append(Paragraph(f"- {escape(' | '.join(parts))}", bullet_style))

        elif sec == "Achievements" and resume.achievements:
            add_heading("Achievements")
            for item in resume.achievements:
                if item.strip():
                    story.append(Paragraph(f"- {escape(item.strip())}", bullet_style))

    if resume.languages:
        add_heading("Languages")
        story.append(Paragraph(escape(", ".join(resume.languages)), body_style))

    if not story:
        story.append(Paragraph("Empty Resume", body_style))

    story.append(Spacer(1, 2))
    doc.build(story)
    return buf.getvalue()
