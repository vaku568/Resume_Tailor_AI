"""Secure PDF, DOCX, and text resume parser using PyMuPDF and python-docx.

Includes:
- Extension allowlist validation
- File size limit checks
- Magic byte signature verification (prevents disguised uploads)
- Safe temporary file handling with guaranteed cleanup
- Section detection and whitespace normalization
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import List, Tuple

from config import ALLOWED_UPLOAD_EXTENSIONS, MAX_TEXT_LENGTH
from models.schemas import ParsedDocument
from services.logger import get_logger

logger = get_logger(__name__)

# Common magic bytes
PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"

SECTION_HEADER_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Summary", re.compile(r"^(professional\s+)?(summary|profile|objective|about\s+me)\s*:?$", re.I)),
    ("Skills", re.compile(r"^(technical\s+|core\s+|key\s+)?(skills|competencies|technologies|tech\s+stack)\s*:?$", re.I)),
    ("Experience", re.compile(r"^(work\s+|professional\s+|employment\s+)?(experience|history|employment)\s*:?$", re.I)),
    ("Projects", re.compile(r"^(key\s+|selected\s+|personal\s+|academic\s+)?projects\s*:?$", re.I)),
    ("Education", re.compile(r"^(education|academic\s+background|academics)\s*:?$", re.I)),
    ("Certifications", re.compile(r"^(certifications?|licenses?|credentials?)\s*:?$", re.I)),
    ("Achievements", re.compile(r"^(achievements?|awards?|honors?|accomplishments?)\s*:?$", re.I)),
    ("Languages", re.compile(r"^languages?\s*:?$", re.I)),
)


class DocumentValidationError(Exception):
    """Raised when an uploaded file fails security, format, or content checks."""


def sanitize_filename(filename: str) -> str:
    """Keep only a safe basename without path traversal characters."""
    base = Path(filename or "resume").name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip()
    return cleaned or "resume"


def validate_upload_bytes(filename: str, data: bytes, max_size_bytes: int) -> str:
    """Validate uploaded resume filename, size, extension, and file signature."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        allowed = ", ".join(ALLOWED_UPLOAD_EXTENSIONS)
        raise DocumentValidationError(
            f"Unsupported file type '{ext or 'unknown'}'. Allowed formats: {allowed}."
        )
    if not data:
        raise DocumentValidationError("The uploaded file is empty.")
    if len(data) > max_size_bytes:
        max_mb = max_size_bytes / (1024 * 1024)
        raise DocumentValidationError(
            f"File exceeds the maximum allowed size of {max_mb:.1f} MB."
        )

    if ext == ".pdf" and not data.lstrip()[:16].startswith(PDF_MAGIC):
        raise DocumentValidationError("Invalid PDF file signature. Please upload a genuine PDF document.")
    if ext == ".docx" and not data.startswith(ZIP_MAGIC):
        raise DocumentValidationError("Invalid DOCX file signature. Please upload a genuine DOCX document.")

    return ext.lstrip(".")


def normalize_text(raw_text: str) -> str:
    """Normalize line endings, bullets, and excess blank lines while preserving structure."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    text = text.replace("\u2022", "- ").replace("\u25cf", "- ").replace("\u25aa", "- ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    normalized_lines: List[str] = []
    blank_streak = 0
    for line in lines:
        if not line:
            blank_streak += 1
            if blank_streak <= 1:
                normalized_lines.append("")
        else:
            blank_streak = 0
            normalized_lines.append(line)
    return "\n".join(normalized_lines).strip()


def detect_sections(text: str) -> List[str]:
    """Identify standard resume sections present in extracted text."""
    found: List[str] = []
    for line in text.split("\n"):
        candidate = line.strip()
        if not candidate or len(candidate) > 60:
            continue
        for section_name, pattern in SECTION_HEADER_PATTERNS:
            if pattern.match(candidate) and section_name not in found:
                found.append(section_name)
    return found


def _extract_pdf_text(file_path: str) -> Tuple[str, int, List[str]]:
    import pymupdf

    warnings: List[str] = []
    text_parts: List[str] = []
    with pymupdf.open(file_path) as doc:
        page_count = doc.page_count
        if page_count == 0:
            raise DocumentValidationError("The PDF document contains no pages.")
        if page_count > 15:
            warnings.append(
                f"Resume has {page_count} pages. Standard resumes are typically 1-2 pages."
            )
        for idx, page in enumerate(doc, start=1):
            page_text = page.get_text("text") or ""
            if page_text.strip():
                text_parts.append(page_text)
            else:
                warnings.append(
                    f"Page {idx} had no selectable text (it may be scanned or image-based)."
                )
    return "\n\n".join(text_parts), page_count, warnings


def _extract_docx_text(file_path: str) -> Tuple[str, int, List[str]]:
    from docx import Document

    warnings: List[str] = []
    doc = Document(file_path)
    parts: List[str] = []

    for para in doc.paragraphs:
        if para.text and para.text.strip():
            parts.append(para.text.strip())

    if doc.tables:
        warnings.append(
            "Tables were detected in the DOCX file. Some ATS parsers struggle with complex table layouts."
        )
        for table in doc.tables:
            for row in table.rows:
                row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_cells:
                    # Deduplicate merged cell echoes while keeping order
                    deduped: List[str] = []
                    for cell in row_cells:
                        if not deduped or deduped[-1] != cell:
                            deduped.append(cell)
                    parts.append(" | ".join(deduped))

    # Approximate page count conservatively from word volume
    joined = "\n".join(parts)
    words = len(joined.split())
    est_pages = max(1, (words + 449) // 450)
    return joined, est_pages, warnings


def parse_resume_bytes(filename: str, data: bytes, max_size_bytes: int = 5 * 1024 * 1024) -> ParsedDocument:
    """Validate and parse uploaded PDF or DOCX bytes with guaranteed temp file cleanup."""
    file_type = validate_upload_bytes(filename, data, max_size_bytes)
    safe_name = sanitize_filename(filename)

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=f".{file_type}") as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        if file_type == "pdf":
            raw, page_count, warnings = _extract_pdf_text(tmp_path)
        else:
            raw, page_count, warnings = _extract_docx_text(tmp_path)
    except DocumentValidationError:
        raise
    except Exception as exc:
        logger.error("Failed to parse uploaded %s file: %s", file_type, exc)
        raise DocumentValidationError(
            f"Could not read the {file_type.upper()} file. Ensure it is not corrupted or password-protected."
        ) from None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                logger.warning("Could not remove temporary upload file.")

    cleaned = normalize_text(raw)
    if len(cleaned) < 40:
        raise DocumentValidationError(
            "Insufficient readable text extracted from the resume. "
            "If this is a scanned PDF image, please upload a text-based PDF or DOCX."
        )
    if len(cleaned) > MAX_TEXT_LENGTH:
        cleaned = cleaned[:MAX_TEXT_LENGTH]
        warnings.append(f"Extracted text was truncated to {MAX_TEXT_LENGTH:,} characters.")

    sections = detect_sections(cleaned)
    if len(sections) < 2:
        warnings.append(
            "Few standard resume section headings were detected. Consider adding clear labels like Summary, Skills, Experience, and Education."
        )

    return ParsedDocument(
        filename=safe_name,
        file_type=file_type,  # type: ignore[arg-type]
        file_size_bytes=len(data),
        raw_text=cleaned,
        page_count=page_count,
        word_count=len(cleaned.split()),
        detected_sections=sections,
        warnings=warnings,
    )


def validate_job_description(jd_text: str, min_chars: int = 40) -> str:
    """Validate and normalize job description text input."""
    cleaned = normalize_text(jd_text or "")
    if len(cleaned) < min_chars:
        raise DocumentValidationError(
            f"Job description is too short (minimum {min_chars} characters required)."
        )
    if len(cleaned) > MAX_TEXT_LENGTH:
        cleaned = cleaned[:MAX_TEXT_LENGTH]
    return cleaned
