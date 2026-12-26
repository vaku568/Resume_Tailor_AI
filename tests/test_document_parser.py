"""Tests for PDF/DOCX validation, magic bytes, parsing, and JD checks."""

from __future__ import annotations

import pytest

from services.document_generator import generate_docx_bytes, generate_pdf_bytes
from services.document_parser import DocumentValidationError, parse_resume_bytes, validate_job_description
from tests.conftest import SAMPLE_JD_TEXT, build_sample_tailored_resume


def test_parse_valid_generated_pdf():
    resume = build_sample_tailored_resume()
    pdf_bytes = generate_pdf_bytes(resume)
    parsed = parse_resume_bytes("jane_resume.pdf", pdf_bytes)
    assert parsed.file_type == "pdf"
    assert parsed.page_count >= 1
    assert "Jane Doe" in parsed.raw_text
    assert "FastAPI" in parsed.raw_text
    assert "Experience" in parsed.detected_sections


def test_parse_valid_generated_docx():
    resume = build_sample_tailored_resume()
    docx_bytes = generate_docx_bytes(resume)
    parsed = parse_resume_bytes("jane_resume.docx", docx_bytes)
    assert parsed.file_type == "docx"
    assert "Jane Doe" in parsed.raw_text
    assert "PostgreSQL" in parsed.raw_text


def test_rejects_disguised_pdf_and_oversized_files():
    with pytest.raises(DocumentValidationError, match="PDF file signature"):
        parse_resume_bytes("fake.pdf", b"not a real pdf file at all")

    with pytest.raises(DocumentValidationError, match="Unsupported file type"):
        parse_resume_bytes("script.exe", b"MZ\x90\x00")

    pdf_bytes = generate_pdf_bytes(build_sample_tailored_resume())
    with pytest.raises(DocumentValidationError, match="maximum allowed size"):
        parse_resume_bytes("big.pdf", pdf_bytes, max_size_bytes=50)


def test_validate_job_description():
    assert len(validate_job_description(SAMPLE_JD_TEXT)) > 40
    with pytest.raises(DocumentValidationError):
        validate_job_description("Too short")
