"""Tests verifying DOCX/PDF exports contain ONLY pure approved resume content."""

from __future__ import annotations

from services.document_generator import generate_docx_bytes, generate_pdf_bytes
from services.document_parser import parse_resume_bytes
from tests.conftest import build_sample_tailored_resume


def test_exports_are_clean_and_valid():
    resume = build_sample_tailored_resume()
    docx_bytes = generate_docx_bytes(resume)
    pdf_bytes = generate_pdf_bytes(resume)

    parsed_docx = parse_resume_bytes("clean.docx", docx_bytes)
    parsed_pdf = parse_resume_bytes("clean.pdf", pdf_bytes)

    for parsed in (parsed_docx, parsed_pdf):
        assert "Jane Doe" in parsed.raw_text
        assert "FastAPI" in parsed.raw_text
        assert "QC score" not in parsed.raw_text
        assert "reviewer note" not in parsed.raw_text.lower()
        assert "agent_3" not in parsed.raw_text.lower()
