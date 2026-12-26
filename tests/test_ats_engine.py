"""Tests for custom Python ATS engine and optional external adapters."""

from __future__ import annotations

from services.ats_engine import CustomATSEngine
from services.external_ats_adapters import run_external_ats_adapters
from tests.conftest import build_sample_jd_analysis, build_sample_tailored_resume


def test_custom_ats_engine_scoring_and_gaps():
    engine = CustomATSEngine()
    score = engine.evaluate(
        resume=build_sample_tailored_resume(),
        jd_analysis=build_sample_jd_analysis(),
    )
    assert 50.0 <= score.overall_score <= 100.0
    assert "Python" in score.matched_mandatory_skills
    assert "FastAPI" in score.matched_keywords
    assert "Kubernetes" in score.missing_mandatory_skills
    assert "ESTIMATED" in score.disclaimer
    assert score.formatting_checks["Valid email address present"] is True


def test_unconfigured_external_ats_adapters_skip_cleanly(test_settings):
    results = run_external_ats_adapters(
        settings=test_settings,
        document_bytes=b"%PDF-1.4 sample",
    )
    assert len(results) == 2
    assert all(r.configured is False and r.executed is False for r in results)
